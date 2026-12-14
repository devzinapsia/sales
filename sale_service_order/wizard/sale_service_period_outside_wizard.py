from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import formatLang


class SaleServicePeriodOutsideWizard(models.TransientModel):
    """Mark periods invoiced or delivered outside the order (by hand, before loading it).
    Each period has its own amount: by default its balance, which is what was usually
    invoiced (the monthly price of its item)."""

    _name = "sale.service.period.outside.wizard"
    _description = "Mark periods invoiced or delivered outside the order"

    order_id = fields.Many2one("sale.order", string="Service order", readonly=True)
    date_to = fields.Date(
        string="Up to the month",
        help="Loads every pending period of the order up to this month (any day of it).",
    )
    line_ids = fields.One2many(
        "sale.service.period.outside.wizard.line", "wizard_id", string="Periods"
    )
    currency_id = fields.Many2one("res.currency", compute="_compute_currency_id")
    outside_reference = fields.Char(
        string="Invoice reference",
        help="Number of the invoice issued outside the order, if known. The same for every "
        "period; leave it empty when they were several invoices.",
    )
    reason = fields.Text(required=True, help="E.g. invoiced by hand before loading the order.")

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_outside"
        )
        res = super().default_get(fields_list)
        periods = self.env["sale.service.order.period"].browse(
            self.env.context.get("default_period_ids") or []
        )
        if periods:
            res["line_ids"] = self._line_commands(periods)
        return res

    @api.depends("line_ids.period_id", "order_id")
    def _compute_currency_id(self):
        for wizard in self:
            wizard.currency_id = (
                wizard.order_id.currency_id or wizard.line_ids.period_id.currency_id[:1]
                or self.env.company.currency_id
            )

    @api.onchange("date_to")
    def _onchange_date_to(self):
        if not self.order_id or not self.date_to:
            return
        month_end = self.date_to + relativedelta(day=31)
        periods = self.order_id.service_period_ids.filtered(
            lambda p: p.date_from <= month_end
            and p.state not in ("ok", "closed", "invoiced_outside")
        )
        self.line_ids = [Command.clear()] + self._line_commands(periods)

    @api.model
    def _line_commands(self, periods):
        return [
            Command.create(
                {
                    "period_id": period.id,
                    "outside_amount": period.outside_amount
                    or (period.amount_cap - period._get_invoiced_in_order()),
                    "outside_delivered": True,
                }
            )
            for period in periods.sorted(lambda p: (p.date_from, p.service_item_number or ""))
        ]

    def action_confirm(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_outside"
        )
        if not self.line_ids:
            raise UserError(_("There are no periods to mark."))
        periods = self.line_ids.period_id
        periods.check_access("read")
        periods.order_id.check_access("write")
        for line in self.line_ids:
            period = line.period_id
            if line.outside_amount < 0:
                raise UserError(_("The amount invoiced outside the order can't be negative."))
            limit = period.amount_cap - period._get_invoiced_in_order()
            if period.currency_id.compare_amounts(line.outside_amount, limit) > 0:
                raise UserError(
                    _(
                        "%(period)s: the amount invoiced outside the order can't exceed the "
                        "balance of the period (%(limit)s).",
                        period=period.name,
                        limit=formatLang(self.env, limit, currency_obj=period.currency_id),
                    )
                )
        for line in self.line_ids:
            # sudo: periods are read-only system records; the permission was checked above
            line.period_id.sudo().write(
                {
                    "outside_delivered": line.outside_delivered,
                    "outside_amount": line.outside_amount,
                    "outside_reference": self.outside_reference,
                }
            )
        for order in periods.order_id:
            order_lines = self.line_ids.filtered(lambda l, o=order: l.period_id.order_id == o)
            total = sum(order_lines.mapped("outside_amount"))
            order.message_post(
                body=Markup("%s<br/>%s<br/>%s") % (
                    _(
                        "%(user)s marked %(count)s periods outside the order, invoiced for "
                        "%(amount)s %(reference)s.",
                        user=self.env.user.name,
                        count=len(order_lines),
                        amount=formatLang(self.env, total, currency_obj=order.currency_id),
                        reference=self.outside_reference or "",
                    ),
                    _("Periods: %s", ", ".join(order_lines.period_id.mapped("name"))),
                    _("Reason: %s", self.reason),
                )
            )
        return {"type": "ir.actions.act_window_close"}


class SaleServicePeriodOutsideWizardLine(models.TransientModel):
    _name = "sale.service.period.outside.wizard.line"
    _description = "Period marked outside the order"

    wizard_id = fields.Many2one(
        "sale.service.period.outside.wizard", required=True, ondelete="cascade"
    )
    period_id = fields.Many2one("sale.service.order.period", required=True, readonly=True)
    service_item_number = fields.Char(related="period_id.service_item_number")
    service_location_id = fields.Many2one(related="period_id.service_location_id")
    date_from = fields.Date(related="period_id.date_from")
    currency_id = fields.Many2one(related="period_id.currency_id")
    amount_cap = fields.Monetary(related="period_id.amount_cap")
    outside_amount = fields.Monetary(
        string="Invoiced outside",
        help="Amount invoiced outside the order for this period, taxes included. By default "
        "its balance. Zero if only the service delivery was issued outside.",
    )
    outside_delivered = fields.Boolean(
        string="Manual delivery",
        help="The service delivery was issued by hand, outside the system (e.g. on paper "
        "before loading the order): no delivery is requested for the period.",
    )
