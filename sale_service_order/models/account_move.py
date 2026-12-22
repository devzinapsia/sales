from collections import defaultdict

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import formatLang


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    service_period_id = fields.Many2one(
        "sale.service.order.period",
        string="Service period",
        index="btree_not_null",
        # A credit note made by reversing the invoice keeps the period, so it frees the
        # balance of the period, the item and the order
        copy=True,
        check_company=True,
    )
    service_discount_reason = fields.Char(
        string="Discount reason",
        copy=True,
        help="Why the period was invoiced with a discount (e.g. a nonconformity in its "
        "service delivery). The discounted amount settles the period.",
    )

    @api.depends("service_period_id")
    def _compute_label(self):
        """The invoice prints the text of the service order as is, without the name of the
        product before it: it is the text the customer's purchase order asks for."""
        service_lines = self.filtered(lambda l: l.service_period_id and l.name)
        super(AccountMoveLine, self - service_lines)._compute_label()
        for line in service_lines:
            line.label = line.name

    def _service_signed_amount(self):
        """Amount of the line for the service caps, taxes included (the purchase orders of
        public bodies carry final prices): invoices add, credit notes subtract."""
        return sum(
            line.price_total * (-1 if line.move_id.move_type == "out_refund" else 1)
            for line in self
        )

    def _service_signed_discount(self):
        """Discount granted on the lines (discount %), taxes included: the difference
        between the line before and after its discount. Invoices add, credit notes
        subtract. A discounted period is settled by it."""
        total = 0.0
        for line in self.filtered(lambda l: l.discount and l.discount < 100):
            gross = line.price_total * 100.0 / (100.0 - line.discount)
            total += (gross - line.price_total) * (-1 if line.move_id.move_type == "out_refund" else 1)
        return total

    def _service_discount_text(self):
        """Printed line of the discount, added to the description of the line."""
        self.ensure_one()
        return _("Discount %(percent)s%%: %(reason)s", percent=formatLang(self.env, self.discount), reason=self.service_discount_reason)

    def _service_apply_discount_text(self):
        """Discounted lines of service periods need their reason, which is printed in the
        description of the line (whether the discount came from the invoicing wizard or
        was typed on the draft invoice)."""
        for line in self.filtered(lambda l: l.service_period_id and l.discount):
            if not (line.service_discount_reason or "").strip():
                raise UserError(
                    _(
                        "The line of %(period)s has a discount: indicate its reason in the "
                        "Discount reason column of the invoice line.",
                        period=line.service_period_id.name,
                    )
                )
            text = line._service_discount_text()
            if text not in (line.name or ""):
                line.name = "%s\n%s" % (line.name, text) if line.name else text

    def _service_signed_settled(self):
        """What the lines settle of their periods: invoiced plus discounted."""
        return self._service_signed_amount() + self._service_signed_discount()


class AccountMove(models.Model):
    _inherit = "account.move"

    service_order_id = fields.Many2one(
        "sale.order",
        string="Service order",
        index="btree_not_null",
        copy=True,
        readonly=True,
        check_company=True,
        domain="[('is_service_order', '=', True)]",
    )
    service_conformity_warning = fields.Text(
        string="Conformity warning",
        copy=False,
        readonly=True,
        help="Places of service without signed conformity when the invoice was created.",
    )
    service_outside_order_warning = fields.Text(
        string="Outside service orders",
        copy=False,
        readonly=True,
        help="Posted by hand while the customer had service orders to invoice for the same "
        "products: the caps of those orders don't control this invoice.",
    )
    service_order_hint = fields.Char(
        compute="_compute_service_order_hint",
        help="Informative: the customer has a valid service order for a product of this "
        "invoice, which is invoiced without going through the order.",
    )

    # === COMPUTE METHODS === #

    @api.depends("partner_id", "invoice_line_ids.product_id", "service_order_id", "move_type", "state")
    def _compute_service_order_hint(self):
        for move in self:
            move.service_order_hint = False
            if move.state != "draft":
                continue
            orders = move._get_service_hint_orders()
            if orders:
                move.service_order_hint = _(
                    "The customer has service orders with these products and periods to invoice "
                    "(%s): invoice them from the order so the caps are controlled. This is only "
                    "a notice: the invoice can be posted.",
                    ", ".join(orders.mapped("name")),
                )

    def _get_service_hint_orders(self, limit=3):
        """Valid service orders of the customer with a product of this invoice and periods
        to invoice: the invoice was made by hand instead of from the order."""
        self.ensure_one()
        if self.move_type != "out_invoice" or self.service_order_id:
            return self.env["sale.order"]
        products = self.invoice_line_ids.product_id
        if not self.partner_id or not products:
            return self.env["sale.order"]
        today = fields.Date.context_today(self)
        return self.env["sale.order"].search(
            [
                ("is_service_order", "=", True),
                ("state", "=", "sale"),
                ("company_id", "=", self.company_id.id),
                ("partner_id", "child_of", self.partner_id.commercial_partner_id.id),
                ("order_line.product_id", "in", products.ids),
                ("service_period_ids.balance", ">", 0),
                ("service_period_ids.closed", "=", False),
                ("service_period_ids.date_from", "<=", today),
            ],
            limit=limit,
        )

    # === BUSINESS METHODS === #

    def _post(self, soft=True):
        self.filtered(lambda m: m.move_type == "out_invoice").invoice_line_ids._service_apply_discount_text()
        self._check_service_order_invoicing()
        posted = super()._post(soft=soft)
        posted._service_record_outside_order()
        return posted

    def _service_record_outside_order(self):
        """An invoice posted by hand while the customer had service orders to invoice for
        the same products: keep the notice in the chatter and on the invoice, so these
        invoices can be found later (filter "Invoiced outside service orders")."""
        for move in self:
            # sudo: the search only reads orders to build the notice, whatever the
            # service order rights of who posts
            orders = move.sudo()._get_service_hint_orders(limit=None)
            if not orders:
                continue
            warning = _(
                "Posted without going through the service orders %(orders)s of the customer, "
                "which have periods to invoice for these products: their caps don't control "
                "this invoice.",
                orders=", ".join(orders.mapped("name")),
            )
            move.sudo().service_outside_order_warning = warning
            move.message_post(body=warning)

    def _check_service_order_invoicing(self):
        """Server-side controls of the invoices of service orders, run when posting invoices
        and credit notes (whatever button or RPC call posts them):

        - caps: per period (its amount), per item (its total) and per order (its total),
          counting posted invoices minus credit notes plus what was invoiced outside the
          order. Exceeding any of them blocks the posting;
        - a credit note can't leave a period below zero;
        - invoicing again a period that already has invoices (complement) needs permission
          10; invoicing a period below its balance (discount) needs permission 7;
        - when the company blocks it, invoicing without signed conformity needs
          permission 11."""
        moves = self.filtered(
            lambda m: m.move_type in ("out_invoice", "out_refund")
            and m.invoice_line_ids.service_period_id
        )
        if not moves:
            return
        new_lines = moves.invoice_line_ids.filtered("service_period_id")
        periods = new_lines.service_period_id
        Period = self.env["sale.service.order.period"]
        user = self.env.user
        su = self.env.su

        def _other_posted(period):
            return period.invoice_line_ids.filtered(
                lambda l: l.parent_state == "posted" and l.move_id not in moves
            )

        period_totals = {}
        for period in periods:
            currency = period.currency_id
            other = _other_posted(period)
            # Discounts (discount % on the lines) settle the period like an invoiced amount
            already = other._service_signed_settled() + period.outside_amount
            period_new_lines = new_lines.filtered(lambda l, p=period: l.service_period_id == p)
            new = period_new_lines._service_signed_settled()
            total = already + new
            period_totals[period] = total
            if currency.compare_amounts(total, period.amount_cap) > 0:
                raise ValidationError(
                    _(
                        "The invoice exceeds the amount of the period %(period)s. Amounts "
                        "with taxes: the period is %(cap)s, it already has %(already)s invoiced and "
                        "this invoice adds %(new)s. Check the price of the invoice line of that "
                        "period.",
                        period=period.name,
                        cap=formatLang(self.env, period.amount_cap, currency_obj=currency),
                        already=formatLang(self.env, already, currency_obj=currency),
                        new=formatLang(self.env, new, currency_obj=currency),
                    )
                )
            if currency.compare_amounts(total, 0.0) < 0:
                raise ValidationError(
                    _(
                        "The credit note leaves the period %(period)s below zero: it credits "
                        "more than what was invoiced.",
                        period=period.name,
                    )
                )
            if su or currency.compare_amounts(new, 0.0) <= 0:
                continue
            if period_new_lines.filtered("discount") and not user.has_group(
                "sale_service_order.group_service_order_discount"
            ):
                raise AccessError(
                    _(
                        "The invoice has a discount on the period %(period)s: it needs the "
                        "permission to authorize discounts.",
                        period=period.name,
                    )
                )
            if currency.compare_amounts(other._service_signed_settled(), 0.0) > 0 and not user.has_group(
                "sale_service_order.group_service_order_complement"
            ):
                raise AccessError(
                    _(
                        "The period %(period)s already has invoices: invoicing a complement "
                        "needs the permission to invoice complements.",
                        period=period.name,
                    )
                )
            if currency.compare_amounts(total, period.amount_cap) < 0 and not user.has_group(
                "sale_service_order.group_service_order_discount"
            ):
                raise AccessError(
                    _(
                        "The invoice leaves a balance in the period %(period)s (a discount): it "
                        "needs the permission to authorize discounts.",
                        period=period.name,
                    )
                )

        def _total_of(other_periods):
            return sum(
                period_totals.get(p, p.invoiced_amount + p.discount_amount) for p in other_periods
            )

        for line in periods.order_line_id:
            total = _total_of(line.service_period_ids)
            if line.currency_id.compare_amounts(total, line.price_total) > 0:
                raise ValidationError(
                    _(
                        "The invoice exceeds the total of the item %(item)s of %(order)s. "
                        "Amounts with taxes: %(total)s would be invoiced out of %(cap)s.",
                        item=line.service_item_number or line.product_id.display_name,
                        order=line.order_id.name,
                        total=formatLang(self.env, total, currency_obj=line.currency_id),
                        cap=formatLang(self.env, line.price_total, currency_obj=line.currency_id),
                    )
                )
        for order in periods.order_id:
            total = _total_of(Period.search([("order_id", "=", order.id)]))
            if order.currency_id.compare_amounts(total, order.amount_total) > 0:
                raise ValidationError(
                    _(
                        "The invoice exceeds the total of the service order %(order)s. "
                        "Amounts with taxes: %(total)s would be invoiced out of %(cap)s.",
                        order=order.name,
                        total=formatLang(self.env, total, currency_obj=order.currency_id),
                        cap=formatLang(self.env, order.amount_total, currency_obj=order.currency_id),
                    )
                )

        if not su:
            for move in moves.filtered(lambda m: m.move_type == "out_invoice"):
                blocked = move.company_id.service_block_invoice_without_signature
                missing = move.invoice_line_ids.service_period_id.filtered(
                    lambda p: p.state in ("pending_delivery", "pending_signature")
                )
                if blocked and missing and user.has_group(
                    "sale_service_order.group_service_order_skip_conformity"
                ):
                    message = _(
                        "%(user)s posted the invoice skipping the conformity block; places "
                        "without conformity: %(places)s.",
                        user=user.name,
                        places=", ".join(missing.service_location_id.mapped("name")),
                    )
                    move.message_post(body=message)
                    move.service_order_id.message_post(body=message)
                elif blocked and missing:
                    raise UserError(
                        _(
                            "%(company)s doesn't invoice without signed conformity, and these "
                            "places of service don't have it: %(places)s.",
                            company=move.company_id.name,
                            places=", ".join(missing.service_location_id.mapped("name")),
                        )
                    )

    def _service_post_conformity_warning(self, warning):
        """Leave the conformity warning shown when creating the invoice in the chatter of
        the invoice and of its service order."""
        for move in self:
            move.service_conformity_warning = warning
            body = Markup("<p>%s</p><p>%s</p>") % (
                _("Invoice created without signed conformity of every place of service:"),
                warning,
            )
            move.message_post(body=body)
            if move.service_order_id:
                move.service_order_id.message_post(
                    body=Markup("<p>%s</p><p>%s</p>") % (
                        _("%(invoice)s created with a conformity warning:", invoice=move.display_name),
                        warning,
                    )
                )
