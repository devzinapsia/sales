import base64

from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype

ALLOWED_SIGNATURE_MIMETYPES = ("application/pdf", "image/jpeg", "image/png", "image/webp")
MAX_SIGNATURE_SIZE = 10 * 1024 * 1024  # 10 MB


class SaleServiceDeliveryGenerateWizard(models.TransientModel):
    _name = "sale.service.delivery.generate.wizard"
    _description = "Generate service deliveries"

    order_ids = fields.Many2many(
        "sale.order",
        "sale_service_delivery_generate_order_rel",
        "wizard_id",
        "order_id",
        string="Service orders",
        required=True,
        domain="[('id', 'in', available_order_ids)]",
        help="By default, every order with places of service still without their service "
        "delivery for the month.",
    )
    available_order_ids = fields.Many2many(
        "sale.order",
        compute="_compute_available_order_ids",
        help="Technical: orders with places of service without service delivery in the month.",
    )
    date = fields.Date(
        required=True,
        default=lambda self: fields.Date.context_today(self) + relativedelta(day=31),
        help="Date of the service deliveries; the period is its month.",
    )

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        res = super().default_get(fields_list)
        orders = self._get_context_orders()
        if orders and "date" in fields_list:
            # From an order: its month, or the last one of its validity if it already ended
            ends = [end for end in orders.mapped("service_end_date") if end]
            if ends and max(ends) < fields.Date.to_date(res.get("date")):
                res["date"] = max(ends)
        if "order_ids" in fields_list and not res.get("order_ids"):
            date = res.get("date") or fields.Date.context_today(self) + relativedelta(day=31)
            res["order_ids"] = [Command.set(self._get_orders_to_deliver(date).ids)]
        return res

    @api.depends("date")
    def _compute_available_order_ids(self):
        for wizard in self:
            orders = self._get_context_orders()
            if not orders and wizard.date:
                orders = self._get_orders_to_deliver(wizard.date)
            wizard.available_order_ids = orders

    @api.onchange("date")
    def _onchange_date(self):
        # Opened from an order, the wizard keeps that order whatever the date
        if self.date and not self._get_context_orders():
            self.order_ids = self._get_orders_to_deliver(self.date)

    @api.model
    def _get_context_orders(self):
        """Orders the wizard was opened from (button of the order), if any."""
        ids = self.env.context.get("service_delivery_order_ids")
        return self.env["sale.order"].browse(ids) if ids else self.env["sale.order"]

    @api.model
    def _get_orders_to_deliver(self, date):
        """Confirmed orders with service deliveries whose places still lack the delivery of
        the month of `date` (orders fully delivered that month aren't proposed)."""
        date = fields.Date.to_date(date)
        month_start = date.replace(day=1)
        month_end = date + relativedelta(day=31)
        periods = self.env["sale.service.order.period"].search(
            [
                ("order_id.is_service_order", "=", True),
                ("order_id.state", "=", "sale"),
                ("requires_delivery", "=", True),
                ("closed", "=", False),
                ("date_from", "<=", month_end),
                ("date_to", ">=", month_start),
                ("company_id", "in", self.env.companies.ids),
            ]
        )
        pending = periods.filtered(
            lambda p: not p.outside_delivered
            and not p.delivery_ids.filtered(lambda d: d.state != "cancel")
        )
        return pending.order_id

    def action_generate(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        deliveries = self.order_ids._generate_service_deliveries(self.date)
        if not deliveries:
            raise UserError(_("Every place of service already has its service delivery for that month."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Service deliveries"),
            "res_model": "sale.service.delivery",
            "view_mode": "list,form",
            "domain": [("id", "in", deliveries.ids)],
        }


class SaleServiceDeliveryCancelWizard(models.TransientModel):
    _name = "sale.service.delivery.cancel.wizard"
    _description = "Cancel a service delivery"

    delivery_id = fields.Many2one("sale.service.delivery", required=True, readonly=True)
    reason = fields.Text(required=True, help="E.g. the form was torn while printing.")

    def action_confirm(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        delivery = self.delivery_id
        delivery.check_access("write")
        if delivery.state not in ("draft", "issued"):
            raise UserError(_("A signed service delivery can't be cancelled."))
        delivery._cancel(self.reason)
        return {"type": "ir.actions.act_window_close"}


class SaleServiceDeliverySignWizard(models.TransientModel):
    _name = "sale.service.delivery.sign.wizard"
    _description = "Register the conformity of a service delivery"

    delivery_id = fields.Many2one("sale.service.delivery", required=True, readonly=True)
    signature_required = fields.Boolean(compute="_compute_signature_required")
    attachment_required = fields.Boolean(compute="_compute_signature_required")
    signed_by = fields.Char(string="Signed by")
    signed_date = fields.Date(string="Signature date")
    observations = fields.Text(
        string="Customer observations",
        help="Only what the customer objected when signing (a complaint, a missing or poorly "
        "rendered service). Filled in, the delivery stays Observed until someone deals with "
        "it and presses Resolve observations; whoever invoices sees them. Leave it empty if "
        "the customer signed without remarks; internal notes go to the chatter.",
    )
    attachment = fields.Binary(string="Signed delivery")
    attachment_name = fields.Char()

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_conformity"
        )
        return super().default_get(fields_list)

    @api.depends("delivery_id")
    def _compute_signature_required(self):
        for wizard in self:
            company = wizard.delivery_id.company_id
            wizard.signature_required = company.service_signature_required
            wizard.attachment_required = company.service_conformity_attachment_required

    def action_confirm(self):
        self.ensure_one()
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_conformity"
        )
        delivery = self.delivery_id
        delivery.check_access("write")
        if delivery.state not in ("issued", "signed", "observed"):
            raise UserError(_("Issue the service delivery before registering its conformity."))
        if self.signature_required and (not self.signed_by or not self.signed_date):
            raise UserError(_("Complete who signed the service delivery and when."))
        content = base64.b64decode(self.attachment or b"")
        if not content and self.attachment_required:
            raise UserError(_("Attach the signed service delivery."))
        attachment = self.env["ir.attachment"]
        if content:
            attachment = self._create_signature_attachment(content)
        delivery._register_conformity(
            self.signed_by, self.signed_date, self.observations, attachment
        )
        return {"type": "ir.actions.act_window_close"}

    def _create_signature_attachment(self, content):
        delivery = self.delivery_id
        if len(content) > MAX_SIGNATURE_SIZE:
            raise UserError(_("The signed service delivery can't be larger than 10 MB."))
        mimetype = guess_mimetype(content)
        if mimetype not in ALLOWED_SIGNATURE_MIMETYPES:
            raise UserError(
                _("The signed service delivery must be a PDF or an image (JPG, PNG or WEBP).")
            )
        # The attachment belongs to the delivery: whoever can read the delivery can read it,
        # and nobody else (ir.attachment checks access through res_model/res_id)
        return self.env["ir.attachment"].create(
            {
                "name": self.attachment_name or _("Signed %s", delivery.name),
                "datas": self.attachment,
                "mimetype": mimetype,
                "res_model": delivery._name,
                "res_id": delivery.id,
            }
        )
