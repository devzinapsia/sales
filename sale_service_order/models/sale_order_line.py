from odoo import _, api, fields, models
from odoo.tools import format_amount

from .service_text import render_service_text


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

    service_date_from = fields.Date(
        string="Rendered from",
        copy=False,
        readonly=True,
        help="Set on items added by an amendment: the item is rendered (and has periods) "
        "from this date on, not from the start of the order.",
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

    # === BUSINESS METHODS === #

    def _get_service_text_values(self, date_from=False, date_to=False, prd=""):
        """Values of the replacement variables for this item and period, as plain text."""
        self.ensure_one()
        order = self.order_id
        place = self.service_location_id

        def _date(value):
            return value.strftime("%d/%m/%Y") if value else ""

        def _amount(value):
            return format_amount(self.env, value, order.currency_id)

        period = ""
        if date_from and date_to:
            period = _("%(date_from)s to %(date_to)s", date_from=_date(date_from), date_to=_date(date_to))
        address = ", ".join(filter(None, [place.street, place.street2, place.city]))
        return {
            "oc": order.client_order_ref or "",
            "expediente": order.file_ref or "",
            "procedimiento": order.procedure_ref or "",
            "renglon": self.service_item_number or "",
            "periodo": period,
            "servicio": place.name or "",
            "direccion_servicio": address,
            "cliente": order.partner_id.commercial_partner_id.name or "",
            "inicio": _date(order.service_start_date),
            "fin": _date(order.service_end_date),
            "total_os": _amount(order.amount_untaxed),
            "total_servicio": _amount(self.price_subtotal),
            "mensual": _amount(self.price_unit),
            "prd": prd or "",
        }

    def _adjust_service_period_rounding(self):
        """Rounded period amounts may add up to a few cents more or less than the item
        total: the last period absorbs the difference, so invoicing every period in full
        reaches exactly the total of the purchase order."""
        for line in self:
            periods = line.service_period_ids.sorted("date_from")
            if not periods or sum(periods.mapped("months")) != line.product_uom_qty:
                continue
            difference = line.price_subtotal - sum(periods.mapped("amount_cap"))
            if difference and not line.currency_id.is_zero(difference):
                last = periods[-1]
                # sudo: periods are read-only system records
                last.sudo().amount_cap = last.amount_cap + difference

    def _render_service_text(self, text, date_from=False, date_to=False, prd=""):
        self.ensure_one()
        return render_service_text(text, self._get_service_text_values(date_from, date_to, prd))

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.order_id.filtered("is_service_order")._sync_service_line_quantities()
        return lines
