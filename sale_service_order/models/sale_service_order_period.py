from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

PERIOD_STATE_SELECTION = [
    ("pending_delivery", "Pending service delivery"),
    ("pending_signature", "Pending conformity"),
    ("pending_invoice", "Pending invoice"),
    ("ok", "Invoiced"),
    ("invoiced_outside", "Invoiced outside the order"),
    ("closed", "Closed"),
]
PENDING_STATES = ("pending_delivery", "pending_signature", "pending_invoice")


class SaleServiceOrderPeriod(models.Model):
    _name = "sale.service.order.period"
    _description = "Service order period"
    _order = "order_id, date_from, order_line_id"
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    order_line_id = fields.Many2one(
        "sale.order.line",
        string="Item",
        required=True,
        ondelete="cascade",
        index=True,
        check_company=True,
    )
    order_id = fields.Many2one(
        related="order_line_id.order_id", store=True, index=True, string="Service order"
    )
    company_id = fields.Many2one(related="order_line_id.company_id", store=True, index=True)
    partner_id = fields.Many2one(
        related="order_id.partner_id", store=True, index=True, string="Customer"
    )
    service_location_id = fields.Many2one(
        related="order_line_id.service_location_id",
        store=True,
        index=True,
        string="Place of service",
    )
    service_order_type_id = fields.Many2one(
        related="order_id.service_order_type_id", store=True, string="Order type"
    )
    service_item_number = fields.Char(related="order_line_id.service_item_number", string="Item number")
    currency_id = fields.Many2one(related="order_id.currency_id")
    date_from = fields.Date(string="From", required=True)
    date_to = fields.Date(string="To", required=True)
    months = fields.Integer(
        required=True,
        default=1,
        help="Calendar months of the validity covered by the period.",
    )
    amount_cap = fields.Monetary(
        string="Period amount",
        required=True,
        help="Monthly price of the item times the months of the period: the most that can be "
        "invoiced for it. Changing the monthly price of an amended order only updates the "
        "pending periods.",
    )
    requires_delivery = fields.Boolean(
        related="order_id.service_order_type_id.requires_delivery",
        string="Requires service delivery",
    )
    closed = fields.Boolean(
        readonly=True,
        copy=False,
        help="The order was closed from an earlier period (e.g. the final order replaced an "
        "extension): the period isn't requested any more.",
    )
    outside_delivered = fields.Boolean(
        string="Manual delivery",
        readonly=True,
        help="The service delivery was issued by hand, outside the system (on paper, before "
        "loading the order): no delivery is requested for the period.",
    )
    outside_amount = fields.Monetary(
        string="Invoiced outside the order",
        readonly=True,
        help="Amount already invoiced for the period outside the order (by hand, before "
        "loading it). It counts for the caps.",
    )
    outside_reference = fields.Char(
        string="Outside invoice reference",
        readonly=True,
    )
    delivery_ids = fields.Many2many(
        "sale.service.delivery",
        "sale_service_delivery_period_rel",
        "period_id",
        "delivery_id",
        string="Service deliveries",
        readonly=True,
    )
    invoice_line_ids = fields.One2many(
        "account.move.line",
        "service_period_id",
        string="Invoice lines",
        readonly=True,
    )
    invoice_ids = fields.Many2many(
        "account.move",
        string="Invoices",
        compute="_compute_invoice_ids",
        compute_sudo=True,
    )
    invoiced_amount = fields.Monetary(
        string="Invoiced",
        compute="_compute_invoiced_amount",
        store=True,
        help="Posted invoices of the order for this period, net of credit notes, plus what "
        "was invoiced outside the order.",
    )
    discount_amount = fields.Monetary(
        string="Discounted",
        compute="_compute_invoiced_amount",
        store=True,
        help="Discounts granted on the posted invoices of the period (discount % of the "
        "invoice line, taxes included), net of credit notes. They settle the period: the "
        "balance doesn't ask for them again.",
    )
    discount_reason = fields.Char(
        string="Discount reason",
        compute="_compute_invoiced_amount",
        store=True,
    )
    balance = fields.Monetary(
        compute="_compute_invoiced_amount",
        store=True,
        help="Amount of the period less what was invoiced and discounted.",
    )
    state = fields.Selection(
        PERIOD_STATE_SELECTION,
        compute="_compute_state",
        store=True,
        index=True,
    )
    is_problem = fields.Boolean(
        string="With problems",
        compute="_compute_is_problem",
        store=True,
        index=True,
        help="A period before the current month that is still pending (service delivery, "
        "conformity or invoice), or the current month reaching its last day without "
        "service delivery. Refreshed every day.",
    )
    period_label = fields.Char(string="Period", compute="_compute_period_label")

    _line_date_uniq = models.Constraint(
        "UNIQUE(order_line_id, date_from)",
        "An item can't have two periods starting the same day.",
    )
    _amounts_positive = models.Constraint(
        "CHECK(amount_cap >= 0 AND COALESCE(outside_amount, 0) >= 0)",
        "Period amounts can't be negative.",
    )
    _dates_order = models.Constraint(
        "CHECK(date_from <= date_to)",
        "A period can't end before it starts.",
    )

    # === COMPUTE METHODS === #

    @api.depends("order_id.name", "service_item_number", "date_from")
    def _compute_name(self):
        for period in self:
            parts = [period.order_id.name or ""]
            if period.service_item_number:
                parts.append(_("Item %s", period.service_item_number))
            if period.date_from:
                parts.append(period.date_from.strftime("%m/%Y"))
            period.name = " - ".join(parts)

    @api.depends("date_from", "date_to")
    def _compute_period_label(self):
        for period in self:
            period.period_label = period._get_period_label()

    @api.depends("invoice_line_ids.move_id")
    def _compute_invoice_ids(self):
        for period in self:
            period.invoice_ids = period.invoice_line_ids.move_id.filtered(
                lambda m: m.state != "cancel"
            )

    @api.depends(
        "amount_cap",
        "outside_amount",
        "invoice_line_ids.parent_state",
        "invoice_line_ids.price_total",
        "invoice_line_ids.discount",
        "invoice_line_ids.service_discount_reason",
        "invoice_line_ids.move_id.move_type",
    )
    def _compute_invoiced_amount(self):
        for period in self:
            # sudo: see _get_invoiced_in_order
            posted = period.sudo().invoice_line_ids.filtered(lambda line: line.parent_state == "posted")
            period.invoiced_amount = posted._service_signed_amount() + period.outside_amount
            period.discount_amount = posted._service_signed_discount()
            period.discount_reason = ", ".join(
                dict.fromkeys(r for r in posted.filtered("discount").mapped("service_discount_reason") if r)
            ) or False
            period.balance = period.amount_cap - period.invoiced_amount - period.discount_amount

    @api.depends(
        "closed",
        "outside_delivered",
        "outside_amount",
        "invoiced_amount",
        "discount_amount",
        "amount_cap",
        "order_id.service_order_type_id.requires_delivery",
        "delivery_ids.state",
    )
    def _compute_state(self):
        for period in self:
            period.state = period._get_state()

    @api.depends("state", "date_to")
    def _compute_is_problem(self):
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        for period in self:
            period.is_problem = period.state in PENDING_STATES and (
                period.date_to < month_start
                or (period.state == "pending_delivery" and period.date_to <= today)
            )

    # === ACTION METHODS === #

    def action_mark_outside(self):
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_outside"
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Outside the order"),
            "res_model": "sale.service.period.outside.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_period_ids": self.ids},
        }

    def action_invoice(self):
        """Invoice the selected periods (Accounting > periods ready to invoice)."""
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_invoice")
        periods = self._get_invoiceable()
        if not periods:
            raise UserError(_("None of the selected periods has a balance to invoice."))
        return periods._action_open_invoice_wizard(preselect_past=False)

    # === BUSINESS METHODS === #

    def _get_invoiceable(self):
        today = fields.Date.context_today(self)
        return self.filtered(
            lambda p: not p.closed
            and p.order_id.state == "sale"
            and p.date_from <= today
            and p.currency_id.compare_amounts(p.balance, 0.0) > 0
        )

    def _action_open_invoice_wizard(self, preselect_past=True):
        return {
            "type": "ir.actions.act_window",
            "name": _("Invoice periods"),
            "res_model": "sale.service.order.invoice.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "service_period_ids": self.ids,
                "service_preselect_past": preselect_past,
            },
        }

    def _get_conformity_warning(self):
        """Plain-text warning listing the places of service whose periods have no signed
        conformity, and the observations of observed deliveries. Empty when all is signed."""
        lines = []
        for period in self.filtered("requires_delivery"):
            label = "%s (%s)" % (period.service_location_id.name, period.date_from.strftime("%m/%Y"))
            delivery_state = period._get_delivery_state()
            if delivery_state == "none":
                lines.append(_("%s: without service delivery", label))
            elif delivery_state == "issued":
                lines.append(_("%s: service delivery without conformity", label))
            for delivery in period.delivery_ids.filtered(lambda d: d.state == "observed"):
                lines.append(
                    _("%(label)s: observed - %(observations)s", label=label, observations=delivery.observations)
                )
        return "\n".join(dict.fromkeys(lines))

    def _get_period_label(self):
        self.ensure_one()
        if not self.date_from or not self.date_to:
            return ""
        return _(
            "%(date_from)s to %(date_to)s",
            date_from=self.date_from.strftime("%d/%m/%Y"),
            date_to=self.date_to.strftime("%d/%m/%Y"),
        )

    def _get_invoiced_in_order(self):
        """Invoiced for the period through the order's own posted invoices, net of credit
        notes (taxes included)."""
        self.ensure_one()
        # sudo: invoiced amounts drive caps and locks, so they can't depend on the
        # accounting rights of whoever triggers the check
        return self.sudo().invoice_line_ids.filtered(
            lambda line: line.parent_state == "posted"
        )._service_signed_amount()

    def _get_delivery_state(self):
        """'none', 'issued' or 'signed' for the service deliveries of the period. A period
        longer than a month (bimonthly, quarterly billing) is signed when every delivery that
        covers it is; an observed delivery counts as signed (whoever invoices sees the
        observations)."""
        self.ensure_one()
        if self.outside_delivered:
            return "signed"
        deliveries = self.delivery_ids.filtered(lambda d: d.state in ("issued", "signed", "observed"))
        if not deliveries:
            return "none"
        if all(d.state in ("signed", "observed") for d in deliveries):
            return "signed"
        return "issued"

    def _get_state(self):
        self.ensure_one()
        if self.closed:
            return "closed"
        currency = self.currency_id or self.env.company.currency_id
        # A discount settles the period like an invoiced amount
        fully_invoiced = currency.compare_amounts(self.invoiced_amount + self.discount_amount, self.amount_cap) >= 0
        if fully_invoiced and self.outside_amount and not self._get_invoiced_in_order():
            return "invoiced_outside"
        if self.requires_delivery and not fully_invoiced:
            delivery_state = self._get_delivery_state()
            if delivery_state == "none":
                return "pending_delivery"
            if delivery_state == "issued":
                return "pending_signature"
        return "ok" if fully_invoiced else "pending_invoice"

    @api.model
    def _iter_period_ranges(self, date_start, date_end, step_months):
        """Yield (date_from, date_to, months) for the periods of a validity: periods of
        step_months months counted from the start month, clipped by the validity."""
        cursor = date_start.replace(day=1)
        while cursor <= date_end:
            next_cursor = cursor + relativedelta(months=step_months)
            date_from = max(cursor, date_start)
            date_to = min(next_cursor - relativedelta(days=1), date_end)
            months = 0
            month = cursor
            while month < next_cursor and month <= date_end:
                months += 1
                month += relativedelta(months=1)
            yield date_from, date_to, months
            cursor = next_cursor

    @api.model
    def _get_month_label(self, date):
        return format_date(self.env, date, date_format="MMMM yyyy")
