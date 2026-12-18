from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Contract terms of a confirmed service order: amount, months and services. The items
# themselves are guarded line by line (create, protected fields, unlink), so their texts
# can still be corrected on an invoiced order.
ORDER_PROTECTED_FIELDS = {"billing_periodicity", "service_invoice_by_location"}
# Texts of an item that may change on an invoiced order, recorded in the chatter
LINE_TEXT_FIELDS = ("invoice_text", "delivery_text")
ORDER_DATE_FIELDS = {"service_start_date", "service_end_date"}
LINE_PROTECTED_FIELDS = {
    "price_unit",
    "product_uom_qty",
    "product_id",
    "service_location_id",
    "discount",
    "tax_ids",
}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    service_has_invoices = fields.Boolean(
        string="Has invoices",
        compute="_compute_service_has_invoices",
        # Invoices must be seen whatever the accounting rights of the user: the lock can't
        # depend on who looks at the order
        compute_sudo=True,
        help="The order has invoices (or periods invoiced outside it): its amount, months and "
        "services can only change through an amendment.",
    )
    service_invoiced_amount = fields.Monetary(
        string="Invoiced",
        compute="_compute_service_progress",
        compute_sudo=True,
    )
    service_progress_invoiced = fields.Float(
        string="Invoiced (%)",
        compute="_compute_service_progress",
        compute_sudo=True,
        help="Invoiced amount over the total of the order.",
    )
    service_progress_time = fields.Float(
        string="Elapsed (%)",
        compute="_compute_service_progress",
        compute_sudo=True,
        help="Elapsed time of the validity. Well below the invoiced percentage means late "
        "invoicing; close to 100% invoiced means the order is reaching its cap.",
    )
    service_discount_amount = fields.Monetary(
        string="Discounts",
        compute="_compute_service_progress",
        compute_sudo=True,
        help="Discounts granted on the invoices (discount %), plus the balance left in past "
        "periods that were invoiced below their amount.",
    )

    @api.depends("service_period_ids.invoice_line_ids", "service_period_ids.outside_amount")
    def _compute_service_has_invoices(self):
        for order in self:
            order.service_has_invoices = any(
                period.outside_amount
                or period.invoice_line_ids.filtered(lambda l: l.parent_state != "cancel")
                for period in order.service_period_ids
            )

    def _compute_service_progress(self):
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        for order in self:
            periods = order.service_period_ids
            invoiced = sum(periods.mapped("invoiced_amount"))
            order.service_invoiced_amount = invoiced
            order.service_progress_invoiced = (
                100.0 * invoiced / order.amount_total if order.amount_total else 0.0
            )
            start, end = order.service_start_date, order.service_end_date
            if start and end and end >= start:
                elapsed = (min(max(today, start), end) - start).days + 1
                order.service_progress_time = 100.0 * elapsed / ((end - start).days + 1)
            else:
                order.service_progress_time = 0.0
            order.service_discount_amount = sum(periods.mapped("discount_amount")) + sum(
                period.balance
                for period in periods
                if period.date_to < month_start
                and not period.closed
                and period.invoiced_amount
                and period.balance > 0
            )

    def action_service_amend(self):
        self.ensure_one()
        self._check_service_group("sale_service_order.group_service_order_amend")
        return {
            "type": "ir.actions.act_window",
            "name": _("Amend service order"),
            "res_model": "sale.service.order.amend.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    # === CRUD METHODS === #

    def write(self, vals):
        if not self.env.su:
            self._check_service_order_change(set(vals))
        res = super().write(vals)
        if ORDER_DATE_FIELDS & set(vals):
            self.filtered(lambda o: o.is_service_order and o.state == "sale")._service_sync_periods()
        return res

    def _check_service_order_change(self, fnames):
        """Who may change the contract terms of a confirmed service order:
        - its validity: special permission 3 (always);
        - amount, months or services: contract users (permission 1) while it has no
          invoices; afterwards only the amendment (permission 2), which records the reason."""
        confirmed = self.filtered(lambda o: o.is_service_order and o.state == "sale")
        if not confirmed:
            return
        if ORDER_DATE_FIELDS & fnames:
            # Without invoices the validity is one more term of the contract (permission 1);
            # afterwards it needs its own permission
            invoiced = confirmed.filtered("service_has_invoices")
            if invoiced:
                invoiced._check_service_group("sale_service_order.group_service_order_dates")
            else:
                confirmed._check_service_group("sale_service_order.group_service_order_create")
        if ORDER_PROTECTED_FIELDS & fnames:
            confirmed._check_service_terms_editable()
        if "service_product_id" in fnames:
            # An order confirmed without service can always get one (it only completes its
            # cost center); changing an existing service follows the other contract terms
            confirmed._check_service_group("sale_service_order.group_service_order_create")
            confirmed.filtered("service_product_id")._check_service_terms_editable()

    def _check_service_terms_editable(self):
        if self.env.su:
            return
        self._check_service_group("sale_service_order.group_service_order_create")
        invoiced = self.filtered("service_has_invoices")
        if invoiced:
            raise AccessError(
                _(
                    "%(orders)s already has invoices: its amount, months and services change "
                    "only with an amendment (special permission), which records the reason.",
                    orders=", ".join(invoiced.mapped("name")),
                )
            )

    def _service_sync_periods(self):
        """After a validity change: create the periods of the new months and drop the
        periods left outside the validity that have no movements (deliveries, invoices or
        outside marks). Periods with movements are kept, as history."""
        Period = self.env["sale.service.order.period"]
        self._generate_service_periods()
        for order in self:
            outside = order.service_period_ids.filtered(
                lambda p: p.date_from > order.service_end_date or p.date_to < order.service_start_date
            )
            removable = outside.filtered(
                lambda p: not p.invoice_line_ids and not p.delivery_ids
                and not p.outside_amount and not p.outside_delivered
            )
            # sudo: periods are read-only system records; the change of validity was
            # authorized by the caller
            removable.sudo().unlink()
        return Period


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            orders = self.env["sale.order"].browse(
                [vals["order_id"] for vals in vals_list if vals.get("order_id")]
            )
            orders.filtered(lambda o: o.is_service_order and o.state == "sale")._check_service_terms_editable()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and LINE_PROTECTED_FIELDS & set(vals):
            self.order_id.filtered(
                lambda o: o.is_service_order and o.state == "sale"
            )._check_service_terms_editable()
        old_texts = {}
        # "Apply texts to all lines" leaves its own message
        if any(fname in vals for fname in LINE_TEXT_FIELDS) and not self.env.context.get("service_skip_text_log"):
            for line in self.filtered(lambda l: l.order_id.is_service_order and l.order_id.state == "sale"):
                old_texts[line] = {fname: line[fname] or "" for fname in LINE_TEXT_FIELDS if fname in vals}
        res = super().write(vals)
        for line, texts in old_texts.items():
            line._service_log_text_change(texts)
        return res

    def _service_log_text_change(self, old_texts):
        """Lines have no chatter: leave the text change of a confirmed item in the chatter
        of its order, with the previous and the new text."""
        self.ensure_one()
        labels = {fname: self._fields[fname].get_description(self.env)["string"] for fname in old_texts}
        changes = [
            Markup("<li>%s: %s &#8594; %s</li>") % (labels[fname], old or "-", self[fname] or "-")
            for fname, old in old_texts.items()
            if (self[fname] or "") != old
        ]
        if changes:
            self.order_id.message_post(
                body=Markup("<p>%s</p><ul>%s</ul>") % (
                    _("Texts of %(item)s changed:", item=self.display_name),
                    Markup("").join(changes),
                ),
            )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_invoiced_service_line(self):
        if self.env.su:
            return
        self.order_id.filtered(
            lambda o: o.is_service_order and o.state == "sale"
        )._check_service_terms_editable()
