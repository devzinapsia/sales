from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleServiceOrderAmendWizard(models.TransientModel):
    _name = "sale.service.order.amend.wizard"
    _description = "Amend a service order"

    order_id = fields.Many2one("sale.order", string="Service order", required=True, readonly=True)
    company_id = fields.Many2one(related="order_id.company_id")
    currency_id = fields.Many2one(related="order_id.currency_id")
    commercial_partner_id = fields.Many2one(related="order_id.partner_id.commercial_partner_id")
    operation = fields.Selection(
        [
            ("price", "Change the monthly price of an item"),
            ("add", "Add an item"),
            ("cut", "Remove an item (cut it at what was invoiced)"),
        ],
        required=True,
        default="price",
    )
    line_id = fields.Many2one(
        "sale.order.line",
        string="Item",
        domain="[('order_id', '=', order_id), ('display_type', '=', False), ('service_cut', '=', False)]",
    )
    new_price = fields.Monetary(
        string="New monthly price",
        help="Applies to the periods without invoices; the invoiced ones keep their amount.",
    )
    effective_date = fields.Date(
        string="From",
        default=fields.Date.context_today,
        help="Month from which the added item is rendered.",
    )
    add_item_number = fields.Char(string="Item number")
    add_location_id = fields.Many2one(
        "res.partner",
        string="Place of service",
        domain="[('is_service_location', '=', True), ('parent_id', '=', commercial_partner_id)]",
    )
    add_product_id = fields.Many2one(
        "product.product",
        string="Product",
        domain="[('type', '=', 'service'), ('sale_ok', '=', True)]",
    )
    add_price = fields.Monetary(string="Monthly price")
    addendum_ref = fields.Char(string="Addendum reference", required=True)
    reason = fields.Text(required=True)

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_amend")
        return super().default_get(fields_list)

    def action_confirm(self):
        self.ensure_one()
        order = self.order_id
        order._check_service_group("sale_service_order.group_service_order_amend")
        order.check_access("write")
        if order.state != "sale" or not order.is_service_order:
            raise UserError(_("Only confirmed service orders are amended."))
        if self.operation == "price":
            detail = self._amend_price()
        elif self.operation == "add":
            detail = self._amend_add()
        else:
            detail = self._amend_cut()
        self._check_not_below_invoiced()
        order.message_post(
            body=Markup("%s<br/>%s<br/>%s") % (
                _("%(user)s amended the order: %(detail)s", user=self.env.user.name, detail=detail),
                _("Addendum: %s", self.addendum_ref),
                _("Reason: %s", self.reason),
            )
        )
        return {"type": "ir.actions.act_window_close"}

    # sudo in the methods below: the contract terms of an invoiced order are locked for
    # every user; this wizard is the only way to change them, after checking the special
    # permission, and it records the change in the chatter.

    def _amend_price(self):
        line = self.line_id
        if not line:
            raise UserError(_("Choose the item."))
        if self.currency_id.compare_amounts(self.new_price, 0.0) < 0:
            raise UserError(_("The monthly price can't be negative."))
        old_price = line.price_unit
        line.sudo().write({"price_unit": self.new_price, "product_uom_qty": line.product_uom_qty})
        # sudo: which periods are invoiced must not depend on the accounting rights of the user
        pending = line.sudo().service_period_ids.filtered(
            lambda p: not p.closed and not p.invoice_line_ids and not p.outside_amount
        )
        for period in pending:
            period.sudo().amount_cap = line.currency_id.round(line.price_reduce_taxexcl * period.months)
        return _(
            "monthly price of item %(item)s from %(old)s to %(new)s (%(count)s pending periods)",
            item=line.service_item_number or line.product_id.display_name,
            old=old_price,
            new=self.new_price,
            count=len(pending),
        )

    def _amend_add(self):
        if not self.add_location_id or not self.add_product_id:
            raise UserError(_("Complete the place of service and the product of the new item."))
        order = self.order_id
        effective_month = max(
            (self.effective_date or order.service_start_date).replace(day=1), order.service_start_date
        )
        line = self.env["sale.order.line"].sudo().create(
            {
                "order_id": order.id,
                "service_item_number": self.add_item_number,
                "service_location_id": self.add_location_id.id,
                "product_id": self.add_product_id.id,
                "price_unit": self.add_price,
                "service_date_from": effective_month,
            }
        )
        order.sudo()._sync_service_line_quantities()
        order.sudo()._generate_service_periods()
        return _(
            "item %(item)s added for %(place)s from %(month)s, %(price)s per month",
            item=self.add_item_number or "",
            place=self.add_location_id.name,
            month=effective_month.strftime("%m/%Y"),
            price=self.add_price,
        )

    def _amend_cut(self):
        line = self.line_id
        if not line:
            raise UserError(_("Choose the item."))
        # sudo: which periods are invoiced must not depend on the accounting rights of the user
        invoiced_periods = line.sudo().service_period_ids.filtered(
            lambda p: p.invoice_line_ids.filtered(lambda l: l.parent_state == "posted") or p.outside_amount
        )
        pending = line.sudo().service_period_ids - invoiced_periods
        pending.filtered(lambda p: not p.closed).sudo().write({"closed": True})
        months = sum(invoiced_periods.mapped("months"))
        line.sudo().write(
            {"service_cut": True, "product_uom_qty": months, "price_unit": line.price_unit}
        )
        return _(
            "item %(item)s removed: cut at %(months)s invoiced months",
            item=line.service_item_number or line.product_id.display_name,
            months=months,
        )

    def _check_not_below_invoiced(self):
        order = self.order_id
        for line in order.order_line.filtered(lambda l: not l.display_type):
            invoiced = sum(line.service_period_ids.mapped("invoiced_amount"))
            if line.currency_id.compare_amounts(line.price_subtotal, invoiced) < 0:
                raise UserError(
                    _(
                        "The total of item %(item)s can't be below what was already invoiced "
                        "(%(invoiced)s).",
                        item=line.service_item_number or line.product_id.display_name,
                        invoiced=invoiced,
                    )
                )
