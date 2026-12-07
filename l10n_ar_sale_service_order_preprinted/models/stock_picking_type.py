from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

CALIBRATION_FIELDS = {
    "service_delivery_report_id",
    "service_print_margin_top_mm",
    "service_print_margin_left_mm",
}


class StockPickingType(models.Model):
    """The delivery book (talonario) of Argentinean delivery guides is the operation type:
    l10n_ar_stock keeps there the document type, the point of sale prefix and the number
    sequence, and l10n_ar_stock_preprinted the print mode. Service deliveries reuse the same
    operation type, so supplies and services consume the numbers of the same paper book."""

    _inherit = "stock.picking.type"

    service_delivery_report_id = fields.Many2one(
        "ir.actions.report",
        string="Service delivery print format",
        domain="[('model', '=', 'sale.service.delivery')]",
        default=lambda self: self.env.ref(
            "l10n_ar_sale_service_order_preprinted.action_report_service_delivery_preprinted_a4",
            raise_if_not_found=False,
        ),
        help="Layout used to print service deliveries on the pre-printed form of this "
        "delivery book. A new form is a new report, maintained by the developers.",
    )
    service_print_margin_top_mm = fields.Float(
        string="Top offset (mm)",
        help="Calibration of the printer: moves every printed field down (or up, negative).",
    )
    service_print_margin_left_mm = fields.Float(
        string="Left offset (mm)",
        help="Calibration of the printer: moves every printed field right (or left, negative).",
    )

    @api.constrains("service_print_margin_top_mm", "service_print_margin_left_mm")
    def _check_service_print_margins(self):
        for picking_type in self:
            if abs(picking_type.service_print_margin_top_mm) > 50 or abs(
                picking_type.service_print_margin_left_mm
            ) > 50:
                raise ValidationError(_("The print offsets must be between -50 and 50 mm."))

    def write(self, vals):
        if CALIBRATION_FIELDS & set(vals) and not self.env.su:
            self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_book")
            if set(vals) <= CALIBRATION_FIELDS:
                # sudo: operation types are inventory administration; the delivery book
                # permission (8) allows changing only the print format and calibration,
                # checked just above, and nothing else of the operation type
                self.check_access("read")
                return super(StockPickingType, self.sudo()).write(vals)
        return super().write(vals)
