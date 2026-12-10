{
    'name': 'DeepVault Zero-Content Witness',
    'version': '17.0.1.0.0',
    'category': 'Document Management',
    'summary': 'Zero-content SHA-256 cryptographic sealing, drift detection, and audit dossiers for Odoo',
    'description': """
        DeepVault Zero-Content Witness computes SHA-256 hashes locally inside Odoo
        and anchors tamper-evident cryptographic seals and verification dossiers to
        the DeepVault ledger without ever transmitting document bytes.
    """,
    'author': 'DeepVault',
    'website': 'https://getdeepvault.com',
    'license': 'LGPL-3',
    'depends': ['base', 'mail'],
    'data': [
        'views/ir_attachment_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
    'application': True,
}
