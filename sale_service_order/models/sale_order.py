from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import formatLang

PERIODICITY_SELECTION = [
    ("1", "Monthly"),
    ("2", "Bimonthly"),
    ("3", "Quarterly"),
    ("6", "Half-yearly"),
]


def service_months_between(date_from, date_to):
    """Number of months covered by a validity, rounding a trailing partial month up.

    01/12/2024 - 30/11/2026 (730 days) is 24 months, as the purchase order says; a validity
    that starts or ends mid-month counts the partial month as a whole one, because it is
    billed as a (clipped) period of its own."""
    if not date_from or not date_to or date_to < date_from:
        return 0
    delta = relativedelta(date_to + timedelta(days=1), date_from)
    return delta.years * 12 + delta.months + (1 if delta.days else 0)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    is_service_order = fields.Boolean(
        string="Is a service order",
        copy=True,
        index=True,
        help="Technical: the order is a service order (a contract), created from the "
        "Service orders menu.",
    )
    service_order_type_id = fields.Many2one(
        "sale.service.order.type",
        string="Order type",
        index=True,
        tracking=True,
        check_company=True,
        domain="[('company_id', 'in', [company_id, False])]",
    )
    service_order_type_description = fields.Text(
        related="service_order_type_id.description",
        string="Order type description",
    )
    service_status = fields.Selection(
        [("draft", "Draft"), ("sale", "Confirmed"), ("cancel", "Cancelled")],
        string="Status",
        compute="_compute_service_status",
        help="Status of the service order: the quotation states of sales don't apply.",
    )
    service_can_edit_dates = fields.Boolean(compute="_compute_service_can_edit_dates")
    service_has_pending_periods = fields.Boolean(
        compute="_compute_service_has_pending_periods",
        help="Technical: some period isn't closed nor fully invoiced.",
    )
    service_requires_linked_order = fields.Boolean(
        related="service_order_type_id.requires_linked_order",
    )
    service_requires_delivery = fields.Boolean(
        related="service_order_type_id.requires_delivery",
    )
    service_commercial_partner_id = fields.Many2one(
        related="partner_id.commercial_partner_id",
        string="Customer entity",
    )
    linked_order_id = fields.Many2one(
        "sale.order",
        string="Linked service order",
        index="btree_not_null",
        tracking=True,
        copy=False,
        check_company=True,
        domain="[('is_service_order', '=', True), ('company_id', '=', company_id), "
        "('id', '!=', id), ('service_order_type_id', 'in', service_allowed_linked_type_ids)]",
        help="The service order this one extends or redetermines, picked from the list when "
        "it is loaded in Odoo: it proposes its data and items, and the previous order lists "
        "this one under Renewed or adjusted by (tab Purchase order data). If the previous "
        "order isn't loaded, leave it empty and type its purchase order number below.",
    )
    service_allowed_linked_type_ids = fields.Many2many(
        "sale.service.order.type",
        compute="_compute_service_allowed_linked_type_ids",
        help="Technical: types the linked order can have (all of them when the order type "
        "doesn't restrict it).",
    )
    linked_order_ref = fields.Char(
        string="Linked purchase order number",
        tracking=True,
        copy=False,
        help="Number of the purchase order this one extends or redetermines, when the "
        "original isn't loaded as a service order (the extensions show it as "
        "'Orden de compra precedente').",
    )
    renewed_by_ids = fields.One2many(
        "sale.order",
        "linked_order_id",
        string="Renewed or adjusted by",
    )
    # Tracked: the purchase order number can be corrected on invoiced orders, the chatter
    # keeps the previous value
    client_order_ref = fields.Char(tracking=True)
    procedure_ref = fields.Char(string="Procedure number", tracking=True)
    file_ref = fields.Char(string="File number", tracking=True)
    administrative_act = fields.Char(string="Administrative act", tracking=True)
    perfection_date = fields.Date(string="Contract perfection date", tracking=True)
    extension_months_accepted = fields.Integer(
        string="Accepts extension (months)",
        tracking=True,
        help="Months of extension the purchase order accepts. Zero means the contract can't "
        "be extended and must be tendered again. Informative: extensions are loaded as new "
        "orders of type Extension, and these months aren't checked.",
    )
    expansion_percent_accepted = fields.Float(
        string="Accepts expansion (%)",
        tracking=True,
        help="Percentage by which the purchase order allows increasing the contract (e.g. "
        "100% means it can be doubled), as stated in its terms. Informative: expansions are "
        "loaded as new orders of type Expansion, and this percentage isn't checked.",
    )
    service_product_id = fields.Many2one(
        "product.product",
        string="Service",
        tracking=True,
        check_company=True,
        domain="[('type', '=', 'service'), ('sale_ok', '=', True), "
        "('company_id', 'in', [company_id, False])]",
        help="Service product billed by the order. It defines the business line and the "
        "default invoice text.",
    )
    service_start_date = fields.Date(string="Start", tracking=True, copy=False)
    service_end_date = fields.Date(string="End", tracking=True, copy=False)
    service_months = fields.Integer(
        string="Months",
        compute="_compute_service_months",
        store=True,
        help="Months of the validity, computed from start and end (730 days are 24 months).",
    )
    billing_periodicity = fields.Selection(
        PERIODICITY_SELECTION,
        string="Billing periodicity",
        default="1",
        tracking=True,
    )
    service_invoice_by_location = fields.Boolean(
        string="Invoice by place of service",
        compute="_compute_service_invoice_by_location",
        store=True,
        readonly=False,
        precompute=True,
        tracking=True,
        help="One invoice per period and place of service, addressed to the place (the tax "
        "data and the receivable stay the customer's). Unchecked, one invoice per period "
        "gathers every place, addressed to the customer of the order. Taken from the "
        "customer; it can't change once the order has invoices.",
    )
    notify_partner_ids = fields.Many2many(
        "res.partner",
        "sale_order_service_notify_partner_rel",
        "order_id",
        "partner_id",
        string="Contacts to notify",
        help="Besides the salesperson of the order (Other information tab), these contacts "
        "receive the expiration alerts.",
    )
    invoice_text_default = fields.Text(
        string="Default invoice text",
        compute="_compute_invoice_text_default",
        store=True,
        readonly=False,
        precompute=True,
        tracking=True,
        help="Copied to each line when it is added. Accepts replacement variables such as "
        "{{periodo}} or {{oc}}.",
    )
    delivery_text_default = fields.Text(
        string="Default service delivery text",
        compute="_compute_delivery_text_default",
        store=True,
        readonly=False,
        precompute=True,
        tracking=True,
        help="Copied to each line when it is added. Accepts replacement variables such as "
        "{{servicio}} or {{periodo}}. Don't use amounts: the service delivery isn't valued.",
    )

    service_period_ids = fields.One2many(
        "sale.service.order.period",
        "order_id",
        string="Periods",
    )
    service_delivery_ids = fields.One2many(
        "sale.service.delivery",
        "order_id",
        string="Service deliveries",
    )
    service_delivery_count = fields.Integer(compute="_compute_service_delivery_count")
    service_problem = fields.Boolean(
        string="With problems",
        compute="_compute_service_problem",
        store=True,
        index=True,
        help="Some period is pending (service delivery, conformity or invoice) after its "
        "month ended.",
    )
    service_renewed = fields.Boolean(
        string="Renewed",
        compute="_compute_service_renewed",
        store=True,
        help="A confirmed order that replaces this one points to it as its linked order.",
    )
    service_closed_from = fields.Date(
        string="Closed from",
        readonly=True,
        copy=False,
        tracking=True,
        help="The periods from this date on were closed (e.g. the final order replaced this "
        "extension).",
    )

    # === COMPUTE METHODS === #

    @api.depends("service_delivery_ids")
    def _compute_service_delivery_count(self):
        for order in self:
            order.service_delivery_count = len(order.service_delivery_ids)

    @api.depends("service_period_ids.is_problem")
    def _compute_service_problem(self):
        for order in self:
            order.service_problem = any(order.service_period_ids.mapped("is_problem"))

    @api.depends(
        "renewed_by_ids.state",
        "renewed_by_ids.service_order_type_id.replaces_linked_order",
    )
    def _compute_service_renewed(self):
        for order in self:
            order.service_renewed = any(
                renewal.state == "sale" and renewal.service_order_type_id.replaces_linked_order
                for renewal in order.renewed_by_ids
            )

    @api.depends("service_order_type_id.allowed_linked_type_ids")
    def _compute_service_allowed_linked_type_ids(self):
        all_types = self.env["sale.service.order.type"].search([])
        for order in self:
            order.service_allowed_linked_type_ids = (
                order.service_order_type_id.allowed_linked_type_ids or all_types
            )

    @api.depends("service_start_date", "service_end_date")
    def _compute_service_months(self):
        for order in self:
            order.service_months = service_months_between(
                order.service_start_date, order.service_end_date
            )

    def _get_default_service_texts(self):
        """Invoice and service delivery texts proposed for the order. Both start with the
        description of the service followed by the place and the period, so one text fits
        every item; the invoice text adds the purchase order."""
        self.ensure_one()
        product = self.service_product_id
        text = (product.description_sale or product.name) if product else False
        # Spanish on purpose: printed as typed on the customer's documents
        delivery_text = text and "%s en {{servicio}} - {{periodo}}" % text
        return delivery_text and "%s - OC {{oc}}" % delivery_text, delivery_text

    def _get_linked_order_with_texts(self):
        """An order linked to a previous one (extension, expansion, redetermination) takes
        its texts."""
        self.ensure_one()
        linked = self.linked_order_id
        if self.state not in ("sale", "cancel") and (
            linked.invoice_text_default or linked.delivery_text_default
        ):
            return linked
        return linked.browse()

    # One compute method per field: with a shared one, an order created with one of the
    # texts would be left without the other
    @api.depends("service_product_id", "linked_order_id")
    def _compute_invoice_text_default(self):
        for order in self:
            linked = order._get_linked_order_with_texts()
            if linked:
                order.invoice_text_default = linked.invoice_text_default
                continue
            order.invoice_text_default = (
                order._get_default_service_texts()[0] or order.invoice_text_default
            )

    @api.depends("service_product_id", "linked_order_id")
    def _compute_delivery_text_default(self):
        """The delivery text keeps what was typed once it has a text of its own."""
        for order in self:
            linked = order._get_linked_order_with_texts()
            if linked:
                order.delivery_text_default = linked.delivery_text_default
                continue
            order.delivery_text_default = (
                order.delivery_text_default or order._get_default_service_texts()[1]
            )

    @api.depends("state")
    def _compute_service_status(self):
        for order in self:
            order.service_status = "draft" if order.state in ("draft", "sent") else order.state

    @api.depends_context("uid")
    def _compute_service_can_edit_dates(self):
        user = self.env.user
        can_dates = user.has_group("sale_service_order.group_service_order_dates")
        can_create = user.has_group("sale_service_order.group_service_order_create")
        for order in self:
            order.service_can_edit_dates = can_dates or (can_create and not order.service_has_invoices)

    @api.depends("service_period_ids.state")
    def _compute_service_has_pending_periods(self):
        for order in self:
            order.service_has_pending_periods = any(
                period.state not in ("ok", "closed", "invoiced_outside")
                for period in order.service_period_ids
            )

    @api.depends("partner_id")
    def _compute_service_invoice_by_location(self):
        for order in self:
            order.service_invoice_by_location = (
                order.partner_id.commercial_partner_id.service_invoice_by_location
            )

    @api.depends("partner_id", "is_service_order")
    def _compute_partner_invoice_id(self):
        """A service order is billed to the customer entity (the parent company) by default,
        not to an invoice address that address_get() could pick: the tender says otherwise
        only exceptionally, and then the user picks the child invoice address."""
        res = super()._compute_partner_invoice_id()
        for order in self.filtered("is_service_order"):
            order.partner_invoice_id = order.partner_id.commercial_partner_id
        return res

    # === CONSTRAINT METHODS === #

    @api.constrains("service_start_date", "service_end_date")
    def _check_service_dates(self):
        for order in self:
            if (
                order.service_start_date
                and order.service_end_date
                and order.service_end_date < order.service_start_date
            ):
                raise ValidationError(
                    _("The end of %(order)s can't be before its start.", order=order.name)
                )

    @api.constrains("state", "service_order_type_id", "linked_order_id", "linked_order_ref")
    def _check_service_linked_order(self):
        for order in self.filtered(lambda o: o.is_service_order and o.state == "sale"):
            if (
                order.service_order_type_id.requires_linked_order
                and not order.linked_order_id
                and not order.linked_order_ref
            ):
                raise ValidationError(
                    _(
                        "%(order)s is of type %(type)s, so it needs the order it extends or "
                        "redetermines: pick a service order or type its number.",
                        order=order.name,
                        type=order.service_order_type_id.name,
                    )
                )

    @api.constrains("service_order_type_id", "linked_order_id")
    def _check_service_linked_order_type(self):
        for order in self.filtered(lambda o: o.is_service_order and o.linked_order_id):
            allowed = order.service_order_type_id.allowed_linked_type_ids
            if allowed and order.linked_order_id.service_order_type_id not in allowed:
                raise ValidationError(
                    _(
                        "An order of type %(type)s can't be linked to %(linked)s, of type "
                        "%(linked_type)s. Allowed types: %(allowed)s.",
                        type=order.service_order_type_id.name,
                        linked=order.linked_order_id.name,
                        linked_type=order.linked_order_id.service_order_type_id.name,
                        allowed=", ".join(allowed.mapped("name")),
                    )
                )

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("is_service_order"):
                continue
            self._check_service_group("sale_service_order.group_service_order_create")
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].with_company(
                    vals.get("company_id")
                ).next_by_code("sale.service.order") or _("New")
        orders = super().create(vals_list)
        orders.filtered("is_service_order")._sync_service_line_quantities()
        orders.filtered("is_service_order")._sync_service_line_products()
        return orders

    def write(self, vals):
        # Items that kept the previous default text take the new one (items with a text of
        # their own keep it; "Apply texts to all lines" overwrites them on purpose)
        old_texts = {}
        for fname, line_fname in (
            ("invoice_text_default", "invoice_text"),
            ("delivery_text_default", "delivery_text"),
        ):
            if fname in vals:
                for order in self.filtered("is_service_order"):
                    old_texts.setdefault(order, []).append((line_fname, order[fname] or "", vals[fname]))
        if "is_service_order" in vals and any(
            order.is_service_order != bool(vals["is_service_order"]) for order in self
        ):
            raise UserError(_("An order can't be turned into a service order or back."))
        res = super().write(vals)
        if {"service_start_date", "service_end_date"} & set(vals):
            self.filtered("is_service_order")._sync_service_line_quantities()
        if {"service_product_id", "order_line"} & set(vals):
            self.filtered("is_service_order")._sync_service_line_products()
        if "order_line" in vals:
            self.filtered(lambda o: o.is_service_order and o.state == "sale")._service_resync_periods()
        for order, changes in old_texts.items():
            for line_fname, old, new in changes:
                order.order_line.filtered(
                    lambda l, f=line_fname, o=old: not l.display_type and (l[f] or "") == o
                ).write({line_fname: new})
        return res

    def _service_resync_periods(self):
        """After changing the items of a confirmed order (allowed while it has no
        invoices): new items get their periods, and the periods without movements take the
        current monthly price."""
        for order in self:
            for line in order.order_line.filtered(lambda l: not l.display_type and not l.service_cut):
                # sudo: periods are read-only system records; the change of the items was
                # already authorized by the lock checks
                for period in line.sudo().service_period_ids.filtered(
                    lambda p: not p.closed and not p.invoice_line_ids and not p.outside_amount
                ):
                    amount = line.currency_id.round(line.price_reduce_taxinc * period.months)
                    if line.currency_id.compare_amounts(amount, period.amount_cap):
                        period.amount_cap = amount
        self._generate_service_periods()
        self.order_line._adjust_service_period_rounding()

    def _sync_service_line_products(self):
        """For now the service is set at order level: every item takes the product of the
        order, keeping its own monthly price. Items already invoiced or delivered keep
        their product (the core doesn't allow changing it)."""
        for order in self.filtered("service_product_id"):
            product = order.service_product_id
            lines = order.order_line.filtered(
                lambda l: not l.display_type and l.product_id != product and l.product_updatable
            )
            for line in lines:
                # sudo: the change of service was already authorized on the order
                line.sudo().write({"product_id": product.id, "price_unit": line.price_unit})

    def get_formview_id(self, access_uid=None):
        """Service orders always open in their own form, also from links outside the
        Service orders menu (invoices, chatter, many2one fields)."""
        if len(self) == 1 and self.is_service_order:
            return self.env.ref("sale_service_order.view_order_form_service_order").id
        return super().get_formview_id(access_uid=access_uid)

    # === ONCHANGE METHODS === #

    @api.onchange("service_start_date", "service_end_date")
    def _onchange_service_dates(self):
        if self.is_service_order:
            self._sync_service_line_quantities()

    @api.onchange("linked_order_id")
    def _onchange_linked_order_id(self):
        """An extension or a redetermination belongs to the same tender as the order it
        links: propose its file and procedure numbers, its customer, service and texts when
        still empty, and its items (place and monthly price) when there are none yet. All
        of it stays editable."""
        linked = self.linked_order_id
        if not self.is_service_order or not linked:
            return
        if linked.file_ref:
            self.file_ref = linked.file_ref
        if linked.procedure_ref:
            self.procedure_ref = linked.procedure_ref
        if not self.partner_id:
            self.partner_id = linked.partner_id
        if not self.service_product_id:
            self.service_product_id = linked.service_product_id
        if not self.order_line.filtered(lambda l: not l.display_type):
            items = linked.order_line.filtered(lambda l: not l.display_type and not l.service_cut)
            self.order_line = [
                Command.create(
                    {
                        "sequence": line.sequence,
                        "service_item_number": line.service_item_number,
                        "service_location_id": line.service_location_id.id,
                        "product_id": (self.service_product_id or line.product_id).id,
                        "product_uom_qty": self.service_months or 1,
                        "price_unit": line.price_unit,
                        "tax_ids": [Command.set(line.tax_ids.ids)],
                        "invoice_text": line.invoice_text,
                        "delivery_text": line.delivery_text,
                    }
                )
                for line in items.sorted("sequence")
            ]

    # === ACTION METHODS === #

    def action_confirm(self):
        service_orders = self.filtered("is_service_order")
        if service_orders:
            self._check_service_group("sale_service_order.group_service_order_create")
        for order in service_orders:
            order._check_service_order_ready()
        res = super().action_confirm()
        service_orders._generate_service_periods()
        # The orders they renew leave the traffic light now: their alerts go away
        service_orders.linked_order_id._service_notify_traffic_light()
        return res

    def action_service_close_from(self):
        self.ensure_one()
        self._check_service_group("sale_service_order.group_service_order_close")
        return {
            "type": "ir.actions.act_window",
            "name": _("Close from a period"),
            "res_model": "sale.service.order.close.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def action_service_mark_outside(self):
        """Mark periods of this order invoiced or delivered outside it, up to a month."""
        self.ensure_one()
        self._check_service_group("sale_service_order.group_service_order_outside")
        return {
            "type": "ir.actions.act_window",
            "name": _("Invoiced outside the order"),
            "res_model": "sale.service.period.outside.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def action_generate_service_deliveries(self):
        self._check_service_group("sale_service_order.group_service_order_user")
        return {
            "type": "ir.actions.act_window",
            "name": _("Generate service deliveries"),
            "res_model": "sale.service.delivery.generate.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_ids": self.ids, "service_delivery_order_ids": self.ids},
        }

    def action_view_service_deliveries(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "sale_service_order.action_service_deliveries"
        )
        action["domain"] = [("order_id", "=", self.id)]
        action["context"] = {"default_order_id": self.id, "default_company_id": self.company_id.id}
        return action

    def action_service_invoice(self):
        self._check_service_group("sale_service_order.group_service_order_invoice")
        periods = self.service_period_ids._get_invoiceable()
        if not periods:
            raise UserError(_("There are no periods with balance to invoice."))
        return periods._action_open_invoice_wizard()

    def action_view_service_invoices(self):
        self.ensure_one()
        invoices = self.env["account.move"].search([("service_order_id", "=", self.id)])
        action = self.env["ir.actions.act_window"]._for_xml_id("account.action_move_out_invoice_type")
        action["domain"] = [("id", "in", invoices.ids)]
        action["context"] = {"create": False}
        return action

    def action_view_service_periods(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "sale_service_order.action_service_order_periods"
        )
        action["domain"] = [("order_id", "=", self.id)]
        action["context"] = {"search_default_group_month": 1}
        return action

    def action_service_apply_texts(self):
        """Copy the default invoice and delivery texts of the order to all its lines,
        overwriting the texts of each line."""
        self._check_service_group("sale_service_order.group_service_order_user")
        self.check_access("write")
        for order in self.filtered("is_service_order"):
            lines = order.order_line.filtered(lambda line: not line.display_type)
            lines.with_context(service_skip_text_log=True).write(
                {
                    "invoice_text": order.invoice_text_default,
                    "delivery_text": order.delivery_text_default,
                }
            )
            order.message_post(
                body=_(
                    "The default invoice and service delivery texts were applied to all the "
                    "lines, overwriting their own texts."
                )
            )
        return True

    # === BUSINESS METHODS === #

    @api.model
    def _check_service_group(self, group_xmlid):
        """Server-side permission check for service order actions: hiding a button isn't
        security, every method reachable by RPC calls this."""
        if self.env.su or self.env.user.has_group(group_xmlid):
            return
        group = self.env.ref(group_xmlid, raise_if_not_found=False)
        # sudo: only to show the name of the missing group in the error message
        raise AccessError(
            _(
                "You need the permission '%(group)s' to do this on service orders.",
                group=group.sudo().full_name if group else group_xmlid,
            )
        )

    def _check_service_order_ready(self):
        self.ensure_one()
        missing = [
            label
            for label, value in (
                (_("Order type"), self.service_order_type_id),
                (_("Service"), self.service_product_id),
                (_("Start"), self.service_start_date),
                (_("End"), self.service_end_date),
            )
            if not value
        ]
        if missing:
            raise UserError(
                _(
                    "Complete %(fields)s before confirming the service order %(order)s.",
                    fields=", ".join(missing),
                    order=self.name,
                )
            )
        lines = self.order_line.filtered(lambda line: not line.display_type)
        if not lines:
            raise UserError(_("The service order %(order)s has no lines.", order=self.name))
        if lines.filtered(lambda line: not line.service_location_id):
            raise UserError(
                _(
                    "Every line of the service order %(order)s needs its place of service.",
                    order=self.name,
                )
            )

    def _generate_service_periods(self):
        """Create the missing periods of every item: one per billing period of the validity,
        clipped by it. Idempotent: existing periods are kept as they are (with their
        deliveries, invoices and amounts), so it can run again after an amendment."""
        Period = self.env["sale.service.order.period"]
        vals_list = []
        for order in self.filtered(lambda o: o.is_service_order and o.state == "sale"):
            if not order.service_start_date or not order.service_end_date:
                continue
            step = int(order.billing_periodicity or "1")
            ranges = list(
                Period._iter_period_ranges(order.service_start_date, order.service_end_date, step)
            )
            for line in order.order_line.filtered(
                lambda line: not line.display_type and not line.service_cut
            ):
                existing = set(line.service_period_ids.mapped("date_from"))
                for date_from, date_to, months in ranges:
                    if date_from in existing:
                        continue
                    if line.service_date_from and date_to < line.service_date_from:
                        continue
                    if order.service_closed_from and date_from >= order.service_closed_from:
                        continue
                    vals_list.append(
                        {
                            "order_line_id": line.id,
                            "date_from": date_from,
                            "date_to": date_to,
                            "months": months,
                            "amount_cap": line.currency_id.round(line.price_reduce_taxinc * months),
                        }
                    )
        # sudo: periods are system records, read-only for every user group; whoever may
        # confirm (or amend) the order generates them through this method only.
        periods = Period.sudo().create(vals_list) if vals_list else Period
        periods.order_line_id._adjust_service_period_rounding()
        return periods

    def _generate_service_deliveries(self, date):
        """Create the missing draft service deliveries of the month of `date`: one per order
        that needs them and place of service with items in that month."""
        Delivery = self.env["sale.service.delivery"]
        month_start = date.replace(day=1)
        month_end = date + relativedelta(day=31)
        vals_list = []
        for order in self.filtered(
            lambda o: o.is_service_order
            and o.state == "sale"
            and o.service_order_type_id.requires_delivery
            and o.service_start_date
            and o.service_end_date
            and o.service_start_date <= month_end
            and o.service_end_date >= month_start
        ):
            period_start = max(month_start, order.service_start_date)
            active_lines = order.order_line.filtered(
                lambda line: not line.display_type
                and line.service_location_id
                and any(
                    p.date_from <= month_end and p.date_to >= month_start and not p.closed
                    for p in line.service_period_ids
                )
            )
            existing = order.service_delivery_ids.filtered(
                lambda d: d.state != "cancel" and d.period_start == period_start
            ).service_location_id
            for place in active_lines.service_location_id - existing:
                vals_list.append(
                    {
                        "order_id": order.id,
                        "company_id": order.company_id.id,
                        "service_location_id": place.id,
                        "date": date,
                    }
                )
        return Delivery.create(vals_list) if vals_list else Delivery

    def _get_update_prices_lines(self):
        """The monthly prices are the ones of the customer's purchase order: changing the
        customer or the price list must not replace them with list prices."""
        if self.is_service_order:
            return self.env["sale.order.line"]
        return super()._get_update_prices_lines()

    def _create_invoices(self, final=False, grouped=False):
        if not self.env.context.get("service_order_invoicing") and self.filtered("is_service_order"):
            raise UserError(
                _(
                    "Service orders are invoiced per period. Open the order and create the "
                    "invoice with the Invoice periods button, or invoice several orders at once "
                    "from Service orders > Invoice periods."
                )
            )
        return super()._create_invoices(final=final, grouped=grouped)

    def _prepare_service_invoice_values(self, date_from, date_to):
        """Header of the invoice of a period. Localizations add their own service dates."""
        self.ensure_one()
        vals = self._prepare_invoice()
        vals["service_order_id"] = self.id
        # The journal of the order wins; then the one of the batch wizard or the settings
        journal_id = (
            self.journal_id.id
            or self.env.context.get("service_invoice_journal_id")
            or self.company_id.service_invoice_journal_id.id
        )
        if journal_id:
            vals["journal_id"] = journal_id
        return vals

    def _create_service_invoices(self, amounts, discounts=None):
        """Create one draft invoice per order and period start, with one line per item.
        Orders invoiced by place of service get one invoice per place too, addressed to it.

        :param amounts: {period: amount to invoice, taxes included}
        :param discounts: {period: (discount %, reason)}: the line is the amount with that
            discount, and the discounted part settles the period
        :return: the invoices"""
        discounts = discounts or {}
        Move = self.env["account.move"]
        groups = {}
        for period, amount in amounts.items():
            order = period.order_id
            place = period.service_location_id if order.service_invoice_by_location else period.browse()
            groups.setdefault((order, period.date_from, place), []).append((period, amount))
        moves = Move
        for (order, date_from, place), items in sorted(
            groups.items(), key=lambda kv: (kv[0][0].id, kv[0][1], kv[0][2].name or "")
        ):
            date_to = max(period.date_to for period, __ in items)
            vals = order._prepare_service_invoice_values(date_from, date_to)
            if place:
                # A child address of the customer: the tax data and the receivable are the
                # commercial partner's, the place shows as the addressee
                vals["partner_id"] = place.id
                vals["partner_shipping_id"] = place.id
            for period, amount in sorted(items, key=lambda i: (i[0].service_item_number or "", i[0].id)):
                line = period.order_line_id
                quantity = period.months or 1
                discount, reason = discounts.get(period, (0.0, ""))
                line_vals = line._prepare_invoice_line(
                    quantity=quantity,
                    price_unit=amount / quantity,
                    discount=discount,
                    name=line._render_service_text(
                        line.invoice_text or line.label, period.date_from, period.date_to
                    ) or line.label,
                    service_period_id=period.id,
                )
                # The amount is before the discount: the line shows the full price and its %
                line_vals["price_unit"] = line._service_price_unit_from_total(amount / quantity)
                if discount:
                    line_vals["service_discount_reason"] = reason
                    line_vals["name"] = "%s\n%s" % (
                        line_vals["name"],
                        _("Discount %(percent)s%%: %(reason)s", percent=formatLang(self.env, discount), reason=reason),
                    )
                line._set_analytic_distribution(line_vals)
                vals["invoice_line_ids"].append(fields.Command.create(line_vals))
            moves |= Move.with_context(default_move_type="out_invoice").create(vals)
        return moves

    def _sync_service_line_quantities(self):
        """The quantity of each line is the number of months of the validity, so the line
        total is months x monthly price with no rounding differences. Lines cut by an
        amendment keep the quantity they were cut to."""
        for order in self:
            if not order.service_months:
                continue
            for line in order.order_line:
                months = order.service_months
                if line.service_date_from:
                    months = service_months_between(
                        max(line.service_date_from, order.service_start_date), order.service_end_date
                    )
                if (
                    not line.display_type
                    and not line.service_cut
                    and line.product_uom_qty != months
                ):
                    # Writing the price with the quantity keeps the monthly price of the
                    # purchase order: a quantity change alone recomputes the price from the
                    # pricelist.
                    # sudo: the quantity is derived from the validity, whose change the
                    # caller already authorized (permission 3 on confirmed orders)
                    line.sudo().write({"product_uom_qty": months, "price_unit": line.price_unit})
