import hashlib
import logging
import uuid
import requests
from datetime import datetime
from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    deepvault_subject_id = fields.Char(
        string='DeepVault Subject ID',
        readonly=True,
        copy=False,
        index=True,
    )
    deepvault_is_sealed = fields.Boolean(
        string='Sealed in DeepVault',
        readonly=True,
        copy=False,
        default=False,
    )
    deepvault_sealed_hash = fields.Char(
        string='Sealed SHA-256',
        readonly=True,
        copy=False,
    )
    deepvault_current_hash = fields.Char(
        string='Local SHA-256',
        compute='_compute_deepvault_status',
    )
    deepvault_status = fields.Selection(
        [
            ('unsealed', 'Unsealed'),
            ('sealed', 'Sealed'),
            ('drifted', 'Drifted (Tamper Alert)'),
        ],
        string='DeepVault Status',
        compute='_compute_deepvault_status',
    )
    deepvault_last_sealed_at = fields.Datetime(
        string='Last Sealed At',
        readonly=True,
        copy=False,
    )
    deepvault_seal_count = fields.Integer(
        string='Seal Count',
        readonly=True,
        copy=False,
        default=0,
    )
    deepvault_system_seal_hash = fields.Char(
        string='System Seal Hash',
        readonly=True,
        copy=False,
    )
    deepvault_audit_log_id = fields.Integer(
        string='Audit Log ID',
        readonly=True,
        copy=False,
    )
    deepvault_meaning = fields.Char(
        string='Attestation Meaning',
        copy=False,
    )

    def _get_deepvault_config(self):
        icp = self.env['ir.config_parameter'].sudo()
        return {
            'api_url': (icp.get_param('deepvault_witness.api_url') or 'https://api.getdeepvault.com').rstrip('/'),
            'api_key': (icp.get_param('deepvault_witness.api_key') or '').strip(),
            'default_meaning': icp.get_param('deepvault_witness.default_meaning') or 'Approved & Sealed in Odoo',
            'db_uuid': icp.get_param('database.uuid') or 'odoo-instance',
            'actor_id': str(uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"odoo:{icp.get_param('database.uuid') or 'odoo-instance'}:user:{self.env.user.id}",
            )),
            'auto_seal_enabled': icp.get_param('deepvault_witness.auto_seal_enabled') == 'True',
            'auto_seal_models': [
                m.strip() for m in (icp.get_param('deepvault_witness.auto_seal_models') or 'account.move,sale.order,purchase.order').split(',') if m.strip()
            ],
        }

    def _compute_local_sha256(self):
        self.ensure_one()
        if self.type != 'binary':
            return False, 0
        if self.store_fname:
            raw = self.sudo()._file_read(self.store_fname) or b''
        else:
            raw = self.with_context(bin_size=False).raw or b''
        if not raw:
            return False, 0
        return hashlib.sha256(raw).hexdigest(), len(raw)

    @api.depends('datas', 'raw', 'deepvault_sealed_hash', 'deepvault_is_sealed')
    def _compute_deepvault_status(self):
        for att in self:
            local_hash, _size = att._compute_local_sha256()
            att.deepvault_current_hash = local_hash or False
            if not att.deepvault_sealed_hash:
                att.deepvault_status = 'unsealed'
            elif local_hash and local_hash == att.deepvault_sealed_hash:
                att.deepvault_status = 'sealed'
            else:
                att.deepvault_status = 'drifted'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        cfg = self._get_deepvault_config()
        if cfg['auto_seal_enabled'] and cfg['api_key']:
            for att in records:
                if (
                    att.type == 'binary'
                    and ('*' in cfg['auto_seal_models'] or att.res_model in cfg['auto_seal_models'])
                    and att.res_id  
                    and (att.mimetype == 'application/pdf' or (att.name or '').lower().endswith('.pdf'))
                ):
                    try:
                        att._seal_with_deepvault(raise_on_error=False, meaning=f"Auto-Sealed ({att.res_model})")
                    except Exception as exc:
                        _logger.warning("DeepVault auto-seal skipped for attachment %s: %s", att.id, exc)
        return records

    def _seal_with_deepvault(self, raise_on_error=True, meaning=None):
        cfg = self._get_deepvault_config()
        if not cfg['api_key']:
            if raise_on_error:
                raise UserError(_('DeepVault API Key is not configured. Go to Settings -> DeepVault Witness.'))
            return False

        for att in self:
            file_hash, file_size = att._compute_local_sha256()
            if not file_hash:
                if raise_on_error:
                    raise UserError(_('Attachment "%s" has no binary content to hash.', att.name))
                continue

            subject_id = att.deepvault_subject_id or str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"odoo:{cfg['db_uuid']}:ir.attachment:{att.id}")
            )
            sig_meaning = (meaning or att.deepvault_meaning or cfg['default_meaning']).strip()

            payload = {
                'file_name': att.name or f'attachment-{att.id}',
                'file_hash': file_hash,
                'file_size': file_size,
                'meaning_of_signature': sig_meaning,
                'document_subject_id': subject_id,
                'odoo_model': att.res_model or 'ir.attachment',
                'odoo_res_id': att.res_id or att.id,
                'odoo_res_name': att.res_name or att.name,
                'actor_name': self.env.user.name,
                'actor_email': self.env.user.email or self.env.user.login,
            }

            try:
                resp = requests.post(
                    f"{cfg['api_url']}/api/v1/integrations/odoo/witness",
                    json=payload,
                    headers={
                        'Authorization': f"Bearer {cfg['api_key']}",
                        'X-Actor-ID': cfg['actor_id'],
                        'X-Actor-Role': 'admin',
                        'X-MFA-Confirmed': 'true',
                        'Content-Type': 'application/json',
                    },
                    timeout=15,
                )
            except requests.RequestException as exc:
                if raise_on_error:
                    raise UserError(_('Failed to reach DeepVault API: %s', str(exc)))
                _logger.warning('DeepVault API unreachable: %s', exc)
                return False

            if resp.status_code != 200:
                msg = resp.text or f'HTTP {resp.status_code}'
                if raise_on_error:
                    raise UserError(_('DeepVault rejected seal (%s): %s', resp.status_code, msg))
                _logger.warning('DeepVault seal failed (%s): %s', resp.status_code, msg)
                return False

            data = resp.json()
            witnessed_dt = fields.Datetime.now()
            if data.get('witnessed_at'):
                try:
                    witnessed_dt = datetime.fromisoformat(
                        data['witnessed_at'].replace('Z', '+00:00')
                    ).replace(tzinfo=None)
                except ValueError:
                    pass

            att.sudo().write({
                'deepvault_subject_id': data.get('subject_id', subject_id),
                'deepvault_is_sealed': True,
                'deepvault_sealed_hash': data.get('file_hash', file_hash),
                'deepvault_last_sealed_at': witnessed_dt,
                'deepvault_seal_count': (att.deepvault_seal_count or 0) + 1,
                'deepvault_system_seal_hash': data.get('system_seal_hash'),
                'deepvault_audit_log_id': data.get('audit_log_id'),
                'deepvault_meaning': sig_meaning,
            })

            if att.res_model and att.res_id and att.res_model in self.env:
                parent = self.env[att.res_model].browse(att.res_id)
                if parent.exists() and hasattr(parent, 'message_post'):
                    parent.message_post(
                        body=_(
                            "DeepVault Cryptographic Seal anchored for <b>%s</b>.<br/>"
                            "SHA-256: <code>%s</code><br/>"
                            "Meaning: %s | Audit Log #%s | "
                            "<a href='/deepvault/dossier/%s' target='_blank'>View Dossier</a>",
                            att.name,
                            file_hash,
                            sig_meaning,
                            data.get('audit_log_id', ''),
                            att.id,
                        )
                    )
        return True

    def action_deepvault_seal(self):
        self._seal_with_deepvault(raise_on_error=True)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Sealed with DeepVault'),
                'message': _('Zero-content SHA-256 seal anchored for %s attachment(s).', len(self)),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_deepvault_refresh_status(self):
        cfg = self._get_deepvault_config()
        if not cfg['api_key']:
            raise UserError(_('DeepVault API Key is not configured.'))

        subject_map = {att.deepvault_subject_id: att for att in self if att.deepvault_subject_id}
        if not subject_map:
            return True

        resp = requests.post(
            f"{cfg['api_url']}/api/v1/integrations/odoo/status",
            json={'subject_ids': list(subject_map.keys())},
            headers={
                'Authorization': f"Bearer {cfg['api_key']}",
                'X-Actor-ID': cfg['actor_id'],
                'X-Actor-Role': 'admin',
                'X-MFA-Confirmed': 'true',
            },
            timeout=15,
        )
        if resp.status_code != 200:
            raise UserError(_('DeepVault status check failed (%s): %s', resp.status_code, resp.text))

        statuses = resp.json()
        for sid, info in statuses.items():
            att = subject_map.get(sid)
            if att and info.get('sealed'):
                att.sudo().write({
                    'deepvault_is_sealed': True,
                    'deepvault_seal_count': info.get('seal_count', att.deepvault_seal_count),
                    'deepvault_sealed_hash': info.get('latest_hash') or att.deepvault_sealed_hash,
                })
        return True

    def action_deepvault_open_dossier(self):
        self.ensure_one()
        if not self.deepvault_subject_id:
            raise UserError(_('This attachment has not been sealed yet.'))
        return {
            'type': 'ir.actions.act_url',
            'url': f'/deepvault/dossier/{self.id}',
            'target': 'new',
        }

    @api.model
    def action_deepvault_seal_from_records(self, records):
        if not records:
            return False
        attachments = self.search([
            ('res_model', '=', records._name),
            ('res_id', 'in', records.ids),
            ('type', '=', 'binary'),
        ])
        attached_ids = set(attachments.mapped('res_id'))
        missing = records.filtered(lambda r: r.id not in attached_ids)
        if missing:
            report = self.env['ir.actions.report'].sudo().search([
                ('model', '=', records._name),
                ('report_type', '=', 'qweb-pdf'),
            ], limit=1)
            if report:
                for rec in missing:
                    pdf_bytes, _fmt = report._render_qweb_pdf(report.id, res_ids=[rec.id])
                    if pdf_bytes:
                        safe_name = (rec.display_name or f'{records._name}-{rec.id}').replace('/', '_')
                        attachments |= self.create({
                            'name': f'{safe_name}.pdf',
                            'type': 'binary',
                            'raw': pdf_bytes,
                            'res_model': records._name,
                            'res_id': rec.id,
                            'mimetype': 'application/pdf',
                        })
        if not attachments:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('No Attachments Found'),
                    'message': _('Selected record(s) have no binary attachments or printable PDF report to seal.'),
                    'type': 'warning',
                    'sticky': False,
                },
            }
        return attachments.action_deepvault_seal()

    def _register_hook(self):
        res = super()._register_hook()
        target_models = [
            'account.move',
            'sale.order',
            'purchase.order',
            'stock.picking',
            'product.template',
            'product.product',
            'mrp.production',
            'quality.check',
            'crm.lead',
            'res.partner',
        ]
        IrModel = self.env['ir.model'].sudo()
        IrServer = self.env['ir.actions.server'].sudo()
        for model_name in target_models:
            model = IrModel.search([('model', '=', model_name)], limit=1)
            if not model:
                continue
            exists = IrServer.search([
                ('name', '=', 'Seal Attachments with DeepVault'),
                ('binding_model_id', '=', model.id),
            ], limit=1)
            if not exists:
                IrServer.create({
                    'name': 'Seal Attachments with DeepVault',
                    'model_id': model.id,
                    'binding_model_id': model.id,
                    'binding_view_types': 'list,form',
                    'state': 'code',
                    'code': "action = env['ir.attachment'].action_deepvault_seal_from_records(records)",
                })
        return res
