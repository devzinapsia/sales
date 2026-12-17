import re

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SaleServiceOrderInvoiceWizard(models.TransientModel):
    _name = "sale.service.order.invoice.wizard"
    _description = "Invoice periods of service orders"

    line_ids = fields.One2many(
        "sale.service.order.invoice.wizard.line", "wizard_id", string="Periods"
    )
    customer_authorization = fields.Char(
        string="Customer authorization",
        help="Reference of the document with which some customers authorize the amount of "
        "each invoice (e.g. a disposition or a note number). It is written where the invoice "
        "text of the item has the {{autorizacion}} variable; without that variable it doesn't "
        "appear on the invoice. Leave it empty if the customer doesn't require it.",
    )
    conformity_warning = fields.Text(compute="_compute_conformity_warning")
    authorization_warning = fields.Char(compute="_compute_authorization_warning")

    @api.depends("customer_authorization", "line_ids.to_invoice", "line_ids.period_id")
    def _compute_authorization_warning(self):
        variable = re.compile(r"\{\{\s*autorizacion\s*\}\}")
        for wizard in self:
            texts = wizard.line_ids.filtered("to_invoice").period_id.order_line_id.mapped("invoice_text")
            wizard.authorization_warning = False
            if wizard.customer_authorization and not any(variable.search(text or "") for text in texts):
                wizard.authorization_warning = _(
                    "No invoice text of these items has the {{autorizacion}} variable, so the "
                    "authorization won't appear on the invoice. Add {{autorizacion}} to the "
                    "invoice text of the items (tab Texts of the order, then apply them to the "
                    "items)."
                )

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
            amounts, authorization=self.customer_authorization or ""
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
        help="Taxes included. By default the balance of the period; lower it for an authorized "
        "discount or an amount set by the customer.",
    )


class SaleServiceOrderInvoiceBatchWizard(models.TransientModel):
    """Batch invoicing, like the generation of service deliveries: one draft invoice per
    order and period, for every period of the chosen month (and earlier ones still
    pending) with its full balance. Discounts and complements are done from each order."""

    _name = "sale.service.order.invoice.batch.wizard"
    _description = "Invoice service orders in batch"

    date = fields.Date(
        string="Month",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1) - relativedelta(days=1),
        help="Periods of the month of this date, and earlier ones still pending, are invoiced. "
        "By default the previous month (service orders are invoiced after the month).",
    )
    order_ids = fields.Many2many(
        "sale.order",
        "sale_service_order_invoice_batch_order_rel",
        "wizard_id",
        "order_id",
        string="Service orders",
        domain="[('is_service_order', '=', True), ('state', '=', 'sale')]",
        help="Leave empty to invoice every service order with periods to invoice.",
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        domain="[('type', '=', 'sale')]",
        default=lambda self: self.env.company.service_invoice_journal_id,
        help="Journal of the invoices of the orders without their own invoicing journal. "
        "By default the one set in the settings of service orders.",
    )
    only_signed = fields.Boolean(
        string="Only periods with conformity",
        default=True,
        help="Skip the periods that still wait for their service delivery or its conformity.",
    )

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_invoice")
        return super().default_get(fields_list)

    def _get_periods(self):
        self.ensure_one()
        month_end = self.date + relativedelta(day=31)
        domain = [
            ("order_id.is_service_order", "=", True),
            ("order_id.state", "=", "sale"),
            ("company_id", "=", self.env.company.id),
            ("closed", "=", False),
            ("date_from", "<=", month_end),
            ("balance", ">", 0),
        ]
        if self.order_ids:
            domain.append(("order_id", "in", self.order_ids.ids))
        periods = self.env["sale.service.order.period"].search(domain)._get_invoiceable()
        if self.only_signed:
            periods = periods.filtered(
                lambda p: p.state not in ("pending_delivery", "pending_signature")
            )
        # Complements of periods already invoiced are decided one by one, from the order
        return periods.filtered(lambda p: not p._get_invoiced_in_order())

    def action_create_invoices(self):
        self.ensure_one()
        SaleOrder = self.env["sale.order"]
        SaleOrder._check_service_group("sale_service_order.group_service_order_invoice")
        periods = self._get_periods()
        if not periods:
            raise UserError(_("There are no periods to invoice for that month."))
        periods.check_access("read")
        periods.order_id.check_access("read")
        moves = SaleOrder.with_context(
            service_order_invoicing=True,
            service_invoice_journal_id=self.journal_id.id,
        )._create_service_invoices({period: period.balance for period in periods})
        for move in moves:
            warning = move.invoice_line_ids.service_period_id._get_conformity_warning()
            if warning:
                move._service_post_conformity_warning(warning)
        action = self.env["ir.actions.act_window"]._for_xml_id("account.action_move_out_invoice_type")
        action["domain"] = [("id", "in", moves.ids)]
        action["context"] = {"create": False}
        return action
