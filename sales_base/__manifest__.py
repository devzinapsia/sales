{
    'name': "Ventas base",
    'summary': "Base module for Zinapsia sales tools: mass price update on pricelists",
    'version': '20.0.1.0.5',
    'category': 'Sales/Sales',
    'author': "Zinapsia",
    'website': "https://www.zinapsia.com",
    'license': 'AGPL-3',
    'depends': [
        'sale',
    ],
    'data': [
        'security/ir.access.csv',
        'views/product_pricelist_views.xml',
        'views/pricelist_mass_update_views.xml',
    ],
    'auto_install': False,
    'installable': True,
    'application': False,
}
