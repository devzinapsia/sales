import base64

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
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
        domain="[('is_service_order', '=', True), ('state', '=', 'sale')]",
    )
    date = fields.Date(
        required=True,
        default=lambda self: fields.Date.context_today(self) + relativedelta(day=31),
        help="Date of the service deliveries; the period is its month.",
    )

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_user")
        return super().default_get(fields_list)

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
    signed_by = fields.Char(string="Signed by")
    signed_date = fields.Date(string="Signature date")
    observations = fields.Text(
        help="Observations written by the customer when signing. Filled in, the delivery "
        "stays Observed and whoever invoices sees them.",
    )
    attachment = fields.Binary(string="Signed delivery", required=True)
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
            wizard.signature_required = wizard.delivery_id.company_id.service_signature_required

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
        if not content:
            raise UserError(_("Attach the signed service delivery."))
        if len(content) > MAX_SIGNATURE_SIZE:
            raise UserError(_("The signed service delivery can't be larger than 10 MB."))
        mimetype = guess_mimetype(content)
        if mimetype not in ALLOWED_SIGNATURE_MIMETYPES:
            raise UserError(
                _("The signed service delivery must be a PDF or an image (JPG, PNG or WEBP).")
            )
        # The attachment belongs to the delivery: whoever can read the delivery can read it,
        # and nobody else (ir.attachment checks access through res_model/res_id)
        attachment = self.env["ir.attachment"].create(
            {
                "name": self.attachment_name or _("Signed %s", delivery.name),
                "datas": self.attachment,
                "mimetype": mimetype,
                "res_model": delivery._name,
                "res_id": delivery.id,
            }
        )
        delivery._register_conformity(
            self.signed_by, self.signed_date, self.observations, attachment
        )
        return {"type": "ir.actions.act_window_close"}
