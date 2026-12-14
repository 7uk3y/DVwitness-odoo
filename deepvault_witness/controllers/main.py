import uuid
import requests
from werkzeug.exceptions import Forbidden, NotFound
from odoo import http
from odoo.http import request


class DeepVaultController(http.Controller):

    def _get_config(self):
        icp = request.env['ir.config_parameter'].sudo()
        api_url = (icp.get_param('deepvault_witness.api_url') or 'https://api.getdeepvault.com').rstrip('/')
        api_key = (icp.get_param('deepvault_witness.api_key') or '').strip()
        db_uuid = icp.get_param('database.uuid') or 'odoo-instance'
        actor_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'odoo:{db_uuid}:user:{request.env.user.id}'))
        headers = {
            'Authorization': f'Bearer {api_key}',
            'X-Actor-ID': actor_id,
            'X-Actor-Role': 'admin',
            'X-MFA-Confirmed': 'true',
        }
        return api_url, api_key, headers

    @http.route('/deepvault/dossier/<int:attachment_id>', type='http', auth='user')
    def proxy_dossier(self, attachment_id, **kwargs):
        att = request.env['ir.attachment'].browse(attachment_id)
        if not att.exists():
            raise NotFound()
        att.check_access_rights('read')
        att.check_access_rule('read')
        if not att.deepvault_subject_id:
            return request.make_response(
                'This attachment has not been sealed with DeepVault yet.',
                headers=[('Content-Type', 'text/plain; charset=utf-8')],
                status=404,
            )

        api_url, api_key, headers = self._get_config()
        if not api_key:
            return request.make_response(
                'DeepVault API Key is not configured.',
                headers=[('Content-Type', 'text/plain; charset=utf-8')],
                status=400,
            )

        params = {}
        if att.deepvault_current_hash:
            params['current_hash'] = att.deepvault_current_hash
        resp = requests.get(
            f"{api_url}/api/v1/vault/subjects/{att.deepvault_subject_id}/dossier",
            params=params,
            headers=headers,
            timeout=15,
        )
        content_type = resp.headers.get('Content-Type', 'text/html; charset=utf-8')
        return request.make_response(
            resp.content,
            headers=[('Content-Type', content_type)],
            status=resp.status_code,
        )

    @http.route('/deepvault/export/<string:kind>', type='http', auth='user')
    def proxy_export(self, kind, **kwargs):
        if not request.env.user.has_group('base.group_system'):
            raise Forbidden()

        endpoint_map = {
            'ledger': ('/api/v1/vault/audit/download', 'deepvault-audit-ledger.csv'),
            'manifest': ('/api/v1/vault/manifest', 'deepvault-asset-manifest.csv'),
        }
        if kind not in endpoint_map:
            raise NotFound()

        api_url, api_key, headers = self._get_config()
        if not api_key:
            return request.make_response('DeepVault API Key is not configured.', status=400)

        path, filename = endpoint_map[kind]
        resp = requests.get(
            f"{api_url}{path}",
            headers=headers,
            timeout=20,
        )
        return request.make_response(
            resp.content,
            headers=[
                ('Content-Type', resp.headers.get('Content-Type', 'text/csv; charset=utf-8')),
                ('Content-Disposition', f'attachment; filename="{filename}"'),
            ],
            status=resp.status_code,
        )

    @http.route('/deepvault/billing/return', type='http', auth='user')
    def billing_return(self, api_key=None, **kwargs):
        if not request.env.user.has_group('base.group_system'):
            raise Forbidden()
        clean_key = (api_key or '').strip()
        if clean_key.startswith('dv_'):
            request.env['ir.config_parameter'].sudo().set_param('deepvault_witness.api_key', clean_key)
        action = request.env.ref('base_setup.action_general_configuration', raise_if_not_found=False)
        target = f'/web#action={action.id}' if action else '/web'
        return request.redirect(target)
