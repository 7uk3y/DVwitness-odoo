{
    'name': 'DeepVault Witness',
    'version': '17.0.1.0.1',
    'category': 'Document Management',
    'summary': 'Zero-content SHA-256 cryptographic sealing, drift detection, and audit dossiers for Odoo',
    'description': """
        DeepVault Witness computes SHA-256 hashes locally inside Odoo    
        and anchors tamper-evident cryptographic seals and verification dossiers to
        the DeepVault ledger without ever transmitting document bytes.
    """,
    'author': 'DeepVault',
    'website': 'https://getdeepvault.com',
    'support': 'support@getdeepvault.com',
    'license': 'LGPL-3',
    'depends': ['base', 'mail'],
    'data': [
        'views/ir_attachment_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'images': [
        'static/description/screenshot5.png',  
        'static/description/screenshot4.png',
        'static/description/screenshot1.png',
        'static/description/screenshot3.png',
        'static/description/screenshot2.png',
    ],
    'installable': True,
    'application': True,
}
