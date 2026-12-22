{
    'name': "Lista de precios por línea de pedido de venta",
    'summary': "Allow each sale order line to use its own price list",
    'version': '20.0.1.1.4',
    'category': 'Sales/Sales',
    'author': "Zinapsia",
    'website': "https://www.zinapsia.com",
    'license': 'AGPL-3',
    'depends': [
        'sale',
    ],
    'data': [
        'views/sale_order_views.xml',
    ],
    'auto_install': False,
    'installable': True,
    'application': False,
}
