from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SaleServiceOrderInvoiceWizard(models.TransientModel):
    _name = "sale.service.order.invoice.wizard"
    _description = "Invoice periods of service orders"

    line_ids = fields.One2many(
        "sale.service.order.invoice.wizard.line", "wizard_id", string="Periods"
    )
    prd = fields.Char(
        string="Customer reference (PRD)",
        help="Reference sent by the customer to enable the amount, e.g. 'según PRD 5580'. "
        "Replaces the {{prd}} variable of the invoice texts.",
    )
    conformity_warning = fields.Text(compute="_compute_conformity_warning")

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_invoice")
        res = super().default_get(fields_list)
        periods = self.env["sale.service.order.period"].browse(
            self.env.context.get("service_period_ids") or []
        )
        preselect_past = self.env.context.get("service_preselect_past")
        month_start = fields.Date.context_today(self).replace(day=1)
        res["line_ids"] = [
            fields.Command.create(
                {
                    "period_id": period.id,
                    "amount": period.balance,
                    "to_invoice": period.date_to < month_start if preselect_past else True,
                }
            )
            for period in periods.sorted(lambda p: (p.order_id.id, p.date_from, p.service_item_number or ""))
        ]
        return res

    @api.depends("line_ids.to_invoice", "line_ids.period_id")
    def _compute_conformity_warning(self):
        for wizard in self:
            wizard.conformity_warning = wizard.line_ids.filtered("to_invoice").period_id._get_conformity_warning()

    def action_create_invoices(self):
        self.ensure_one()
        SaleOrder = self.env["sale.order"]
        SaleOrder._check_service_group("sale_service_order.group_service_order_invoice")
        lines = self.line_ids.filtered("to_invoice")
        if not lines:
            raise UserError(_("Select the periods to invoice."))
        periods = lines.period_id
        periods.check_access("read")
        periods.order_id.check_access("read")
        user = self.env.user
        amounts = {}
        special = []
        for line in lines:
            period = line.period_id
            currency = period.currency_id
            if period.closed:
                raise UserError(_("The period %s is closed.", period.name))
            if currency.compare_amounts(line.amount, 0.0) <= 0:
                raise UserError(_("The amount to invoice of %s must be positive.", period.name))
            if currency.compare_amounts(line.amount, period.balance) > 0:
                raise UserError(
                    _(
                        "%(period)s: the amount to invoice can't exceed its balance (%(balance)s).",
                        period=period.name,
                        balance=period.balance,
                    )
                )
            if currency.compare_amounts(line.amount, period.balance) < 0 and not user.has_group(
                "sale_service_order.group_service_order_discount"
            ):
                raise AccessError(
                    _(
                        "%(period)s: invoicing less than the balance (a discount) needs the "
                        "permission to authorize discounts.",
                        period=period.name,
                    )
                )
            if period._get_invoiced_in_order() and not user.has_group(
                "sale_service_order.group_service_order_complement"
            ):
                raise AccessError(
                    _(
                        "%(period)s already has invoices: invoicing a complement needs the "
                        "permission to invoice complements.",
                        period=period.name,
                    )
                )
            if currency.compare_amounts(line.amount, period.balance) < 0:
                special.append((period, _("discount: %(amount)s invoiced of a balance of %(balance)s",
                                          amount=line.amount, balance=period.balance)))
            if period._get_invoiced_in_order():
                special.append((period, _("complement of an already invoiced period: %(amount)s",
                                          amount=line.amount)))
            amounts[period] = line.amount
        moves = SaleOrder.with_context(service_order_invoicing=True)._create_service_invoices(
            amounts, prd=self.prd or ""
        )
        for period, detail in special:
            period.order_id.message_post(
                body=_("%(user)s authorized on %(period)s a %(detail)s.",
                       user=self.env.user.name, period=period.name, detail=detail)
            )
        for move in moves:
            warning = move.invoice_line_ids.service_period_id._get_conformity_warning()
            if warning:
                move._service_post_conformity_warning(warning)
        action = self.env["ir.actions.act_window"]._for_xml_id("account.action_move_out_invoice_type")
        if len(moves) == 1:
            action.update(views=[(False, "form")], res_id=moves.id)
        else:
            action["domain"] = [("id", "in", moves.ids)]
        return action


class SaleServiceOrderInvoiceWizardLine(models.TransientModel):
    _name = "sale.service.order.invoice.wizard.line"
    _description = "Period to invoice"

    wizard_id = fields.Many2one("sale.service.order.invoice.wizard", required=True, ondelete="cascade")
    period_id = fields.Many2one("sale.service.order.period", required=True, readonly=True)
    to_invoice = fields.Boolean(string="Invoice", default=True)
    order_id = fields.Many2one(related="period_id.order_id")
    service_location_id = fields.Many2one(related="period_id.service_location_id")
    service_item_number = fields.Char(related="period_id.service_item_number")
    date_from = fields.Date(related="period_id.date_from")
    state = fields.Selection(related="period_id.state")
    currency_id = fields.Many2one(related="period_id.currency_id")
    balance = fields.Monetary(related="period_id.balance")
    amount = fields.Monetary(
        string="Amount to invoice",
        help="Untaxed. By default the balance of the period; lower it for an authorized "
        "discount or an amount set by the customer.",
    )
