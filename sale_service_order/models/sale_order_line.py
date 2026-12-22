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
        compute="_compute_service_item_number",
        store=True,
        readonly=False,
        precompute=True,
        help="Item (renglón) number of the customer's purchase order, as stated in it. New "
        "items propose the next number. It names the item in periods, service deliveries and "
        "invoices, orders the invoice lines and is the {{renglon}} variable of the texts.",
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
        compute="_compute_invoice_text",
        store=True,
        readonly=False,
        precompute=True,
        help="Text of the invoice line of each period. Accepts replacement variables.",
    )
    delivery_text = fields.Text(
        string="Service delivery text",
        compute="_compute_delivery_text",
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
    def _compute_service_item_number(self):
        """Propose the next number of the order; numbers typed by hand are kept."""
        for line in self:
            if line.service_item_number or not line.order_id.is_service_order or line.display_type:
                continue
            numbers = [
                int(other.service_item_number)
                for other in line.order_id.order_line
                if other != line and (other.service_item_number or "").isdigit()
            ]
            line.service_item_number = str(max(numbers, default=0) + 1)

    # New lines take the default texts of their order; afterwards each line keeps its own
    # texts (the order's 'apply to lines' action overwrites them on purpose). One compute
    # method per field: with a shared one, a line created with one of the texts would be left
    # without the other
    @api.depends("order_id")
    def _compute_invoice_text(self):
        for line in self:
            line.invoice_text = line.invoice_text or line.order_id.invoice_text_default

    @api.depends("order_id")
    def _compute_delivery_text(self):
        for line in self:
            line.delivery_text = line.delivery_text or line.order_id.delivery_text_default

    @api.depends("service_item_number", "service_location_id")
    def _compute_display_name(self):
        """Items of service orders are named by their item number and place of service."""
        super()._compute_display_name()
        for line in self.filtered(lambda l: l.is_service_order and not l.display_type):
            parts = []
            if line.service_item_number:
                parts.append(_("Item %s", line.service_item_number))
            if line.service_location_id:
                parts.append(line.service_location_id.name)
            if parts:
                line.display_name = " - ".join(parts)

    # === BUSINESS METHODS === #

    def _get_service_text_values(self, date_from=False, date_to=False):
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
            "total_os": _amount(order.amount_total),
            "total_servicio": _amount(self.price_total),
            "mensual": _amount(self.price_unit),
        }

    def _service_price_unit_from_total(self, unit_total):
        """Unit price of an invoice line that must add up to `unit_total` taxes included.
        The full monthly amount keeps the monthly price of the order as is (no tax back and
        forth, so no cent differences); a lower amount is scaled from it."""
        self.ensure_one()
        price = self.price_unit * (1.0 - (self.discount or 0.0) / 100.0)
        full = self.price_reduce_taxinc
        if not full or self.currency_id.compare_amounts(unit_total, full) == 0:
            return price
        return price * unit_total / full

    def _adjust_service_period_rounding(self):
        """Rounded period amounts may add up to a few cents more or less than the item
        total: the last period absorbs the difference, so invoicing every period in full
        reaches exactly the total of the purchase order."""
        for line in self:
            periods = line.service_period_ids.sorted("date_from")
            if not periods or sum(periods.mapped("months")) != line.product_uom_qty:
                continue
            difference = line.price_total - sum(periods.mapped("amount_cap"))
            if difference and not line.currency_id.is_zero(difference):
                last = periods[-1]
                # sudo: periods are read-only system records
                last.sudo().amount_cap = last.amount_cap + difference

    def _render_service_text(self, text, date_from=False, date_to=False):
        self.ensure_one()
        return render_service_text(text, self._get_service_text_values(date_from, date_to))

    def _service_has_movements(self):
        """The item has invoices, service deliveries or periods marked outside the order."""
        self.ensure_one()
        # sudo: movements decide what can be deleted, whatever the rights of the user
        periods = self.sudo().service_period_ids
        return bool(
            self.sudo().invoice_lines
            or periods.invoice_line_ids
            or periods.delivery_ids.filtered(lambda d: d.state != "cancel")
            or any(p.outside_amount or p.outside_delivered for p in periods)
        )

    def _check_line_unlink(self):
        """An item of a confirmed service order can be deleted while it has no movements
        (its periods go with it); afterwards it is cut with an amendment."""
        blocked = super()._check_line_unlink()
        return blocked.filtered(lambda line: not line.is_service_order or line._service_has_movements())

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.order_id.filtered("is_service_order")._sync_service_line_quantities()
        return lines
