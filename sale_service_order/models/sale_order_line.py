from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    is_service_order = fields.Boolean(
        related="order_id.is_service_order",
        store=True,
        index=True,
    )
    service_item_number = fields.Char(
        string="Item",
        help="Item (renglón) of the customer's purchase order.",
    )
    service_location_id = fields.Many2one(
        "res.partner",
        string="Place of service",
        index="btree_not_null",
        domain="[('is_service_location', '=', True)]",
        help="Delivery address of the customer where the service is rendered. A place can "
        "have several items.",
    )
    invoice_text = fields.Text(
        string="Invoice text",
        compute="_compute_service_texts",
        store=True,
        readonly=False,
        precompute=True,
        help="Text of the invoice line of each period. Accepts replacement variables.",
    )
    delivery_text = fields.Text(
        string="Service delivery text",
        compute="_compute_service_texts",
        store=True,
        readonly=False,
        precompute=True,
        help="Text of the service delivery of each period. Accepts replacement variables.",
    )
    service_cut = fields.Boolean(
        string="Cut",
        copy=False,
        readonly=True,
        help="The line was removed from the order after being invoiced: its quantity is "
        "frozen at what was already invoiced.",
    )

    service_period_ids = fields.One2many(
        "sale.service.order.period",
        "order_line_id",
        string="Periods",
    )

    # === COMPUTE METHODS === #

    @api.depends("order_id")
    def _compute_service_texts(self):
        """New lines take the default texts of their order; afterwards each line keeps its
        own texts (the order's 'apply to lines' action overwrites them on purpose)."""
        for line in self:
            order = line.order_id
            if not line.invoice_text:
                line.invoice_text = order.invoice_text_default
            if not line.delivery_text:
                line.delivery_text = order.delivery_text_default

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.order_id.filtered("is_service_order")._sync_service_line_quantities()
        return lines
