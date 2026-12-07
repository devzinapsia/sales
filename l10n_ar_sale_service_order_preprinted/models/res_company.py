from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    service_delivery_picking_type_id = fields.Many2one(
        "stock.picking.type",
        string="Service deliveries book",
        check_company=True,
        domain="[('company_id', '=', id), ('l10n_ar_document_type_id', '!=', False), "
        "('l10n_ar_voucher_print_mode', '=', 'preprinted')]",
        help="Pre-printed delivery book (operation type with delivery guide) proposed for new "
        "service deliveries. Usually the same book as the supplies deliveries (point of sale "
        "0001).",
    )
