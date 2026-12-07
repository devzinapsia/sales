from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleServicePeriodOutsideWizard(models.TransientModel):
    _name = "sale.service.period.outside.wizard"
    _description = "Mark periods invoiced or delivered outside the order"

    period_ids = fields.Many2many(
        "sale.service.order.period",
        "sale_service_period_outside_wizard_rel",
        "wizard_id",
        "period_id",
        string="Periods",
        required=True,
        readonly=True,
    )
    currency_id = fields.Many2one(related="period_ids.currency_id")
    outside_delivered = fields.Boolean(
        string="Delivered outside the order",
        help="The service delivery was issued outside the system (e.g. on paper).",
    )
    outside_amount = fields.Monetary(
        string="Invoiced outside the order",
        help="Amount already invoiced for EACH selected period outside the order. Zero "
        "removes the mark.",
    )
    outside_reference = fields.Char(
        string="Invoice reference",
        help="Number of the invoice issued outside the order, if known.",
    )
    reason = fields.Text(required=True)

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_outside"
        )
        res = super().default_get(fields_list)
        period_ids = self.env.context.get("default_period_ids") or []
        periods = self.env["sale.service.order.period"].browse(period_ids)
        if len(periods) == 1:
            res.update(
                outside_delivered=periods.outside_delivered,
                outside_amount=periods.outside_amount or periods.amount_cap,
                outside_reference=periods.outside_reference,
            )
        return res

    def action_confirm(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_outside"
        )
        periods = self.period_ids
        periods.check_access("read")
        periods.order_id.check_access("write")
        if self.outside_amount < 0:
            raise UserError(_("The amount invoiced outside the order can't be negative."))
        for period in periods:
            limit = period.amount_cap - period._get_invoiced_in_order()
            if period.currency_id.compare_amounts(self.outside_amount, limit) > 0:
                raise UserError(
                    _(
                        "%(period)s: the amount invoiced outside the order can't exceed the "
                        "balance of the period (%(limit)s).",
                        period=period.name,
                        limit=limit,
                    )
                )
        # sudo: periods are read-only system records; the permission was checked above
        periods.sudo().write(
            {
                "outside_delivered": self.outside_delivered,
                "outside_amount": self.outside_amount,
                "outside_reference": self.outside_reference,
            }
        )
        for order in periods.order_id:
            order_periods = periods.filtered(lambda p, o=order: p.order_id == o)
            order.message_post(
                body=Markup("%s<br/>%s<br/>%s") % (
                    _(
                        "%(user)s marked periods outside the order: delivered %(delivered)s, "
                        "invoiced %(amount)s %(reference)s.",
                        user=self.env.user.name,
                        delivered=_("yes") if self.outside_delivered else _("no"),
                        amount=self.outside_amount,
                        reference=self.outside_reference or "",
                    ),
                    _("Periods: %s", ", ".join(order_periods.mapped("name"))),
                    _("Reason: %s", self.reason),
                )
            )
        return {"type": "ir.actions.act_window_close"}
