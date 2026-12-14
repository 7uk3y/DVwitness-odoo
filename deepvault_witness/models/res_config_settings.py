import uuid
import requests
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    deepvault_api_url = fields.Char(
        string='DeepVault API URL',
        config_parameter='deepvault_witness.api_url',
        default='https://api.getdeepvault.com',
    )
    deepvault_api_key = fields.Char(
        string='DeepVault API Key',
        config_parameter='deepvault_witness.api_key',
    )
    deepvault_partner_code = fields.Char(
        string='MSP / Reseller Partner Code',
        config_parameter='deepvault_witness.partner_code',
    )
    deepvault_default_meaning = fields.Char(
        string='Default Attestation Meaning',
        config_parameter='deepvault_witness.default_meaning',
        default='Approved & Sealed in Odoo',
    )
    deepvault_auto_seal_enabled = fields.Boolean(
        string='Auto-Seal Generated PDFs',
        config_parameter='deepvault_witness.auto_seal_enabled',
        default=False,
    )
    deepvault_auto_seal_models = fields.Char(
        string='Auto-Seal Models (comma-separated)',
        config_parameter='deepvault_witness.auto_seal_models',
        default='account.move,sale.order,purchase.order',
    )

    deepvault_plan_tier = fields.Char(string='Plan Tier', compute='_compute_deepvault_account')
    deepvault_quota_summary = fields.Char(string='Usage & Trial Status', compute='_compute_deepvault_account')

    def _deepvault_headers(self, api_key):
        db_uuid = self.env['ir.config_parameter'].sudo().get_param('database.uuid') or 'odoo-instance'
        actor_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'odoo:{db_uuid}:user:{self.env.user.id}'))
        return {
            'Authorization': f'Bearer {api_key}',
            'X-Actor-ID': actor_id,
            'X-Actor-Role': 'admin',
            'X-MFA-Confirmed': 'true',
        }

    @api.depends('deepvault_api_key', 'deepvault_api_url')
    def _compute_deepvault_account(self):
        for rec in self:
            api_key = (rec.deepvault_api_key or '').strip()
            api_url = (rec.deepvault_api_url or 'https://api.getdeepvault.com').rstrip('/')
            if not api_key:
                rec.deepvault_plan_tier = 'Not Connected'
                rec.deepvault_quota_summary = 'Click "Start 14-Day Free Trial" or paste an API key.'
                continue
            try:
                resp = requests.get(
                    f'{api_url}/api/v1/integrations/odoo/account',
                    headers=rec._deepvault_headers(api_key),
                    timeout=3,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    tier = (data.get('plan_tier') or 'trial').upper()
                    used = data.get('seals_used', 0)
                    limit = data.get('max_objects', 500)
                    days = data.get('trial_days_remaining')
                    expired = data.get('trial_expired')
                    rec.deepvault_plan_tier = 'Pro Plan' if tier == 'PRO' else '14-Day Free Trial'
                    if tier == 'PRO':
                        rec.deepvault_quota_summary = f'{used} / {limit} seals used (Active Pro)'
                    elif expired:
                        rec.deepvault_quota_summary = f'{used} / {limit} seals used — Trial Expired (Upgrade to Pro)'
                    else:
                        rec.deepvault_quota_summary = f'{used} / {limit} seals used — {days} day(s) remaining'
                else:
                    rec.deepvault_plan_tier = 'Auth Error'
                    rec.deepvault_quota_summary = f'API returned HTTP {resp.status_code}'
            except requests.RequestException:
                rec.deepvault_plan_tier = 'Unreachable'
                rec.deepvault_quota_summary = 'Could not reach DeepVault API.'

    def action_deepvault_start_trial(self):
        self.ensure_one()
        icp = self.env['ir.config_parameter'].sudo()
        api_url = (self.deepvault_api_url or 'https://api.getdeepvault.com').rstrip('/')
        db_uuid = icp.get_param('database.uuid') or 'unknown-odoo'
        company = self.env.company
        admin_email = self.env.user.email or company.email or self.env.user.login
        if '@' not in (admin_email or ''):
            raise UserError(_('Please set a valid email address on your Odoo user or company before starting a trial.'))

        payload = {
            'company_name': company.name or 'Odoo Organization',
            'admin_email': admin_email,
            'instance_id': f'odoo:{db_uuid}',
            'partner_code': (self.deepvault_partner_code or '').strip() or None,
        }
        try:
            resp = requests.post(f'{api_url}/api/v1/sandbox/signup', json=payload, timeout=15)
        except requests.RequestException as exc:
            raise UserError(_('Could not reach DeepVault API: %s', str(exc)))

        if resp.status_code not in (200, 201):
            raise UserError(_('Trial activation failed (%s): %s', resp.status_code, resp.text))

        data = resp.json()
        icp.set_param('deepvault_witness.api_url', api_url)
        icp.set_param('deepvault_witness.api_key', data['api_key'])
        if self.deepvault_partner_code:
            icp.set_param('deepvault_witness.partner_code', self.deepvault_partner_code.strip())
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_deepvault_upgrade_pro(self):
        self.ensure_one()
        api_key = (self.deepvault_api_key or '').strip()
        api_url = (self.deepvault_api_url or 'https://api.getdeepvault.com').rstrip('/')
        if not api_key:
            raise UserError(_('Activate a Free Trial or enter an API Key first.'))

        base_url = (self.env['ir.config_parameter'].sudo().get_param('web.base.url') or 'http://localhost:8069').rstrip('/')
        payload = {
            'return_url': f'{base_url}/deepvault/billing/return',
            'customer_email': self.env.user.email or self.env.company.email or None,
        }
        try:
            resp = requests.post(
                f'{api_url}/api/v1/billing/create-checkout-session',
                json=payload,
                headers=self._deepvault_headers(api_key),
                timeout=15,
            )
        except requests.RequestException as exc:
            raise UserError(_('Could not reach DeepVault API: %s', str(exc)))
        if resp.status_code != 200:
            raise UserError(_('Could not create Stripe Checkout session (%s): %s', resp.status_code, resp.text))

        checkout_url = resp.json().get('checkout_url')
        if not checkout_url:
            raise UserError(_('DeepVault did not return a Stripe Checkout URL.'))
        return {
            'type': 'ir.actions.act_url',
            'url': checkout_url,
            'target': 'self',
        }

    def action_deepvault_manage_billing(self):
        self.ensure_one()
        api_key = (self.deepvault_api_key or '').strip()
        api_url = (self.deepvault_api_url or 'https://api.getdeepvault.com').rstrip('/')
        if not api_key:
            raise UserError(_('No DeepVault API Key configured.'))

        base_url = (self.env['ir.config_parameter'].sudo().get_param('web.base.url') or 'http://localhost:8069').rstrip('/')
        action = self.env.ref('base_setup.action_general_configuration', raise_if_not_found=False)
        return_url = f'{base_url}/web#action={action.id}' if action else f'{base_url}/web'
        try:
            resp = requests.post(
                f'{api_url}/api/v1/billing/create-portal-session',
                json={'return_url': return_url},
                headers=self._deepvault_headers(api_key),
                timeout=15,
            )
        except requests.RequestException as exc:
            raise UserError(_('Could not reach DeepVault API: %s', str(exc)))
        if resp.status_code != 200:
            raise UserError(_('Could not open Stripe Billing Portal (%s): %s', resp.status_code, resp.text))

        portal_url = resp.json().get('portal_url')
        if not portal_url:
            raise UserError(_('DeepVault did not return a Stripe Billing Portal URL.'))
        return {
            'type': 'ir.actions.act_url',
            'url': portal_url,
            'target': 'new',
        }        

    def action_deepvault_download_ledger(self):
        return {'type': 'ir.actions.act_url', 'url': '/deepvault/export/ledger', 'target': 'new'}

    def action_deepvault_download_manifest(self):
        return {'type': 'ir.actions.act_url', 'url': '/deepvault/export/manifest', 'target': 'new'}
