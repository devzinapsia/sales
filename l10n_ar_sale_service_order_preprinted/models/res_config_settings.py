from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    service_delivery_picking_type_id = fields.Many2one(
        related="company_id.service_delivery_picking_type_id",
        readonly=False,
        string="Service deliveries book",
        domain="[('company_id', '=', company_id), ('l10n_ar_document_type_id', '!=', False), "
        "('l10n_ar_voucher_print_mode', '=', 'preprinted')]",
        help="Pre-printed delivery book (operation type with delivery guide) proposed for new "
        "service deliveries. Usually the same book as the supplies deliveries (point of sale "
        "0001).",
    )
