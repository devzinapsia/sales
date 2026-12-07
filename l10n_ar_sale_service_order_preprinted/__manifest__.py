{
    "name": "Remitos de servicio preimpresos (Argentina)",
    "summary": "Imprime el remito de servicio sobre el formulario preimpreso de remitos, "
    "con el talonario del tipo de operación",
    "version": "19.0.1.0.1",
    "category": "Localization/Argentina",
    "license": "AGPL-3",
    "author": "Zinapsia",
    "website": "https://www.zinapsia.com",
    "depends": [
        "sale_service_order",
        "l10n_ar_stock_preprinted",
    ],
    "data": [
        "report/service_delivery_preprinted_report.xml",
        "views/stock_picking_type_views.xml",
        "views/sale_service_delivery_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "auto_install": True,
    "application": False,
    "installable": True,
}
