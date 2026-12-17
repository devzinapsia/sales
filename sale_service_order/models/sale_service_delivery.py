from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

DELIVERY_STATE_SELECTION = [
    ("draft", "Draft"),
    ("issued", "Issued"),
    ("signed", "Signed"),
    ("observed", "Observed"),
    ("cancel", "Cancelled"),
]
# Fields that only the workflow methods (after their permission checks) may change
WORKFLOW_FIELDS = {
    "state",
    "signed_by",
    "signed_date",
    "observations",
    "signature_attachment_id",
    "conformity_user_id",
    "conformity_date",
    "cancel_reason",
}


def last_day_of_month(date):
    return date + relativedelta(day=31)


class SaleServiceDelivery(models.Model):
    _name = "sale.service.delivery"
    _description = "Service delivery"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"
    _check_company_auto = True

    name = fields.Char(
        string="Number",
        copy=False,
        tracking=True,
        index="trigram",
        help="Number of the pre-printed form. It can be corrected until the delivery is "
        "printed.",
    )
    order_id = fields.Many2one(
        "sale.order",
        string="Service order",
        required=True,
        index=True,
        tracking=True,
        check_company=True,
        domain="[('is_service_order', '=', True), ('state', '=', 'sale'), "
        "('service_order_type_id.requires_delivery', '=', True), ('company_id', '=', company_id)]",
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        index=True,
        default=lambda self: self.env.company,
    )
    partner_id = fields.Many2one(
        related="order_id.partner_id", store=True, index=True, string="Customer"
    )
    commercial_partner_id = fields.Many2one(
        related="order_id.partner_id.commercial_partner_id", string="Customer entity"
    )
    service_location_id = fields.Many2one(
        "res.partner",
        string="Place of service",
        required=True,
        index=True,
        tracking=True,
        domain="[('is_service_location', '=', True), ('parent_id', '=', commercial_partner_id)]",
    )
    date = fields.Date(
        required=True,
        tracking=True,
        default=lambda self: last_day_of_month(fields.Date.context_today(self)),
        help="By default the last day of the current month. The period is the month of the "
        "date, clipped by the validity of the order.",
    )
    period_start = fields.Date(
        compute="_compute_period", store=True, readonly=False, required=True, precompute=True
    )
    period_end = fields.Date(
        compute="_compute_period", store=True, readonly=False, required=True, precompute=True
    )
    order_line_ids = fields.Many2many(
        "sale.order.line",
        "sale_service_delivery_order_line_rel",
        "delivery_id",
        "line_id",
        string="Items",
        compute="_compute_order_lines",
        store=True,
        precompute=True,
        help="Items of the order for this place of service. They are printed with quantity 1.",
    )
    period_ids = fields.Many2many(
        "sale.service.order.period",
        "sale_service_delivery_period_rel",
        "delivery_id",
        "period_id",
        string="Periods",
        compute="_compute_period_ids",
        store=True,
    )
    description = fields.Text(
        compute="_compute_description",
        store=True,
        readonly=False,
        precompute=True,
        help="Delivery texts of the items, with the variables replaced. Editable: changes here "
        "don't modify the defaults of the order.",
    )
    state = fields.Selection(
        DELIVERY_STATE_SELECTION, default="draft", required=True, tracking=True, index=True, copy=False
    )
    signed_by = fields.Char(string="Signed by", tracking=True, copy=False)
    signed_date = fields.Date(string="Signature date", tracking=True, copy=False)
    observations = fields.Text(
        string="Customer observations",
        copy=False,
        tracking=True,
        help="Only what the customer objected when signing (a complaint, a missing or poorly "
        "rendered service). It leaves the delivery Observed until someone deals with it and "
        "presses Resolve observations. Not for internal notes: use the chatter for those.",
    )
    signature_attachment_id = fields.Many2one(
        "ir.attachment", string="Signed delivery", copy=False, readonly=True
    )
    conformity_user_id = fields.Many2one(
        "res.users", string="Conformity registered by", readonly=True, copy=False
    )
    conformity_date = fields.Datetime(string="Conformity registered on", readonly=True, copy=False)
    cancel_reason = fields.Text(copy=False, tracking=True)
    printed = fields.Boolean(
        copy=False,
        readonly=True,
        help="The delivery was printed on the pre-printed form: its number is burnt.",
    )

    _location_period_uniq = models.UniqueIndex(
        "(order_id, service_location_id, period_start) WHERE state != 'cancel'",
        "There is already a service delivery for this order, place of service and period.",
    )

    # === COMPUTE METHODS === #

    @api.depends("date", "order_id.service_start_date", "order_id.service_end_date")
    def _compute_period(self):
        for delivery in self:
            if not delivery.date:
                delivery.period_start = delivery.period_end = False
                continue
            start = delivery.date.replace(day=1)
            end = last_day_of_month(delivery.date)
            order = delivery.order_id
            if order.service_start_date:
                start = max(start, order.service_start_date)
            if order.service_end_date:
                end = min(end, order.service_end_date)
            delivery.period_start = start
            delivery.period_end = max(start, end)

    @api.depends("order_id.order_line.service_location_id", "service_location_id")
    def _compute_order_lines(self):
        for delivery in self:
            delivery.order_line_ids = delivery.order_id.order_line.filtered(
                lambda line, d=delivery: not line.display_type
                and line.service_location_id == d.service_location_id
            )

    @api.depends(
        "order_line_ids.service_period_ids", "period_start", "period_end"
    )
    def _compute_period_ids(self):
        for delivery in self:
            delivery.period_ids = delivery.order_line_ids.service_period_ids.filtered(
                lambda p, d=delivery: d.period_start
                and d.period_end
                and p.date_from <= d.period_end
                and p.date_to >= d.period_start
            )

    @api.depends("order_line_ids", "period_start", "period_end")
    def _compute_description(self):
        for delivery in self:
            texts = []
            for line in delivery.order_line_ids.sorted(lambda l: (l.service_item_number or "", l.id)):
                text = line._render_service_text(
                    line.delivery_text, delivery.period_start, delivery.period_end
                ).strip()
                # Several items of the same place usually share the text: print it once
                if text and text not in texts:
                    texts.append(text)
            delivery.description = "\n\n".join(texts)

    @api.depends("name", "state")
    def _compute_display_name(self):
        for delivery in self:
            delivery.display_name = delivery.name or _("Draft service delivery")

    # === CONSTRAINT METHODS === #

    @api.constrains("order_id", "service_location_id", "period_start", "period_end")
    def _check_delivery_order(self):
        for delivery in self:
            order = delivery.order_id
            if not order.service_order_type_id.requires_delivery:
                raise ValidationError(
                    _(
                        "%(order)s is of type %(type)s, which has no service deliveries.",
                        order=order.name,
                        type=order.service_order_type_id.name,
                    )
                )
            if delivery.service_location_id not in order.order_line.service_location_id:
                raise ValidationError(
                    _(
                        "%(place)s isn't a place of service of %(order)s.",
                        place=delivery.service_location_id.display_name,
                        order=order.name,
                    )
                )
            if delivery.period_start > delivery.period_end:
                raise ValidationError(_("The period of a service delivery can't end before it starts."))
            if (
                order.service_start_date
                and order.service_end_date
                and (
                    delivery.period_end < order.service_start_date
                    or delivery.period_start > order.service_end_date
                )
            ):
                raise ValidationError(
                    _(
                        "The period of the service delivery is outside the validity of %(order)s.",
                        order=order.name,
                    )
                )

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        for vals in vals_list:
            # The form sends the default draft state and empty conformity fields: only
            # real workflow values are refused
            workflow = {
                key for key in WORKFLOW_FIELDS & set(vals)
                if vals[key] and not (key == "state" and vals[key] == "draft")
            }
            if workflow and not self.env.su:
                raise AccessError(_("Service deliveries are created as drafts."))
            if vals.get("order_id") and not vals.get("company_id"):
                vals["company_id"] = self.env["sale.order"].browse(vals["order_id"]).company_id.id
        # The uniqueness index skips cancelled deliveries: pending cancellations must reach
        # the database before inserting their replacement
        self.flush_model(["state"])
        return super().create(vals_list)

    def write(self, vals):
        # Chatter and activity bookkeeping isn't a change of the delivery itself
        changed = {key for key in vals if not key.startswith(("message_", "activity_"))}
        if not self.env.su and changed:
            if WORKFLOW_FIELDS & changed:
                raise AccessError(
                    _("The status and the conformity of a service delivery change only through its buttons.")
                )
            self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
            for delivery in self:
                if delivery.state not in ("draft", "issued"):
                    raise UserError(
                        _("%(delivery)s is %(state)s: it can't be changed.",
                          delivery=delivery.display_name,
                          state=dict(self._fields["state"]._description_selection(self.env))[delivery.state])
                    )
                if "name" in vals and delivery.printed and vals["name"] != delivery.name:
                    self.env["sale.order"]._check_service_group(
                        "sale_service_order.group_service_order_book"
                    )
                if delivery.state != "draft" and {
                    "order_id", "service_location_id", "date", "period_start", "period_end"
                } & changed:
                    raise UserError(_("Only draft service deliveries can change their order, place or period."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_drafts(self):
        for delivery in self:
            if delivery.state != "draft" or delivery.name:
                raise UserError(
                    _("%(delivery)s has a number: cancel it instead, so the number stays registered.",
                      delivery=delivery.display_name)
                )

    # === ACTION METHODS === #

    def action_issue(self):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        self.check_access("write")
        for delivery in self:
            if delivery.state != "draft":
                raise UserError(_("Only draft service deliveries can be issued."))
            if not delivery.order_line_ids:
                raise UserError(_("The service delivery has no items for this place of service."))
            number = delivery.name or delivery._get_next_number()
            if not number:
                raise UserError(_("Type the number of the pre-printed form before issuing it."))
            # sudo: the state moves only through this method, after the checks above
            delivery.sudo().write({"name": number, "state": "issued"})
        return True

    def action_cancel(self):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        self.check_access("write")
        return {
            "type": "ir.actions.act_window",
            "name": _("Cancel service delivery"),
            "res_model": "sale.service.delivery.cancel.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_delivery_id": self.ensure_one().id},
        }

    def action_register_conformity(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_conformity")
        self.check_access("read")
        if self.state not in ("issued", "signed", "observed"):
            raise UserError(_("Issue the service delivery before registering its conformity."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Register conformity"),
            "res_model": "sale.service.delivery.sign.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_delivery_id": self.id},
        }

    def action_resolve_observation(self):
        """The observations of the customer were dealt with (e.g. a discount was invoiced):
        the delivery goes from Observed to Signed, keeping the observations as history."""
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_conformity")
        self.check_access("write")
        for delivery in self:
            if delivery.state != "observed":
                raise UserError(_("Only observed service deliveries can be resolved."))
            # sudo: the state moves only through this method, after the checks above
            delivery.sudo().state = "signed"
            delivery.message_post(
                body=_(
                    "%(user)s marked the observations as resolved: the service delivery is "
                    "signed. Observations: %(observations)s",
                    user=self.env.user.name,
                    observations=delivery.observations or "-",
                )
            )
        return True

    def action_print(self):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        self.check_access("read")
        if self.filtered(lambda d: d.state in ("draft", "cancel")):
            raise UserError(_("Issue the service delivery before printing it."))
        return self._get_print_action()

    # === BUSINESS METHODS === #

    def _get_next_number(self):
        """Number proposed when issuing. Without a pre-printed delivery book the number is
        typed by hand; the Argentinean pre-printed module proposes it from the book."""
        self.ensure_one()
        return False

    def _get_print_action(self):
        # sudo: flagging the delivery as printed is a side effect of printing, allowed to
        # every user who may print it (checked by the caller)
        self.sudo().printed = True
        return self.env.ref("sale_service_order.action_report_service_delivery").report_action(self)

    def _cancel(self, reason):
        for delivery in self:
            if delivery.state == "cancel":
                continue
            # sudo: the state moves only through the cancel wizard, which checks the
            # permission and the current state first
            delivery.sudo().write({"state": "cancel", "cancel_reason": reason})
            delivery.message_post(
                body=Markup("%s<br/>%s") % (
                    _("%(user)s cancelled the service delivery %(number)s; the number stays registered.",
                      user=self.env.user.name, number=delivery.name or ""),
                    _("Reason: %s", reason),
                )
            )

    def _register_conformity(self, signed_by, signed_date, observations, attachment):
        self.ensure_one()
        correction = self.state in ("signed", "observed")
        state = "observed" if (observations or "").strip() else "signed"
        vals = {
            "state": state,
            "signed_by": signed_by,
            "signed_date": signed_date,
            "observations": observations,
            "conformity_user_id": self.env.user.id,
            "conformity_date": fields.Datetime.now(),
        }
        # A correction without a new file keeps the signed delivery already attached
        if attachment or not correction:
            vals["signature_attachment_id"] = attachment.id
        # sudo: conformity fields move only through the conformity wizard, which checks
        # the special permission first
        self.sudo().write(vals)
        values = {
            "user": self.env.user.name,
            "state": dict(self._fields["state"]._description_selection(self.env))[state],
            "signer": signed_by or "-",
            "date": signed_date.strftime("%d/%m/%Y") if signed_date else "-",
        }
        if correction:
            body = _(
                "%(user)s corrected the conformity (it replaces the previous one): %(state)s, "
                "signed by %(signer)s on %(date)s.",
                **values,
            )
        else:
            body = _(
                "%(user)s registered the conformity: %(state)s, signed by %(signer)s on %(date)s.",
                **values,
            )
        if state == "observed":
            body = Markup("%s<br/>%s") % (body, _("Observations: %s", observations))
        self.message_post(body=body, attachment_ids=attachment.ids)
        self.order_id.message_post(
            body=_("Conformity of %(delivery)s (%(place)s, %(period)s): %(state)s.",
                   delivery=self.name, place=self.service_location_id.name,
                   period=self.period_start.strftime("%m/%Y"),
                   state=dict(self._fields["state"]._description_selection(self.env))[state])
        )
