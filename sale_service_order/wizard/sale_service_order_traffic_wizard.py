from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.sale_order_traffic_light import MANUAL_COLORS, TRAFFIC_LIGHT_SELECTION


class SaleServiceOrderTrafficWizard(models.TransientModel):
    _name = "sale.service.order.traffic.wizard"
    _description = "Change the traffic light of a service order"

    order_id = fields.Many2one("sale.order", string="Service order", required=True, readonly=True)
    action = fields.Selection(
        [
            ("manual", "Set the color by hand"),
            ("automatic", "Back to the automatic color"),
            ("not_renewed", "Mark as not renewed"),
        ],
        required=True,
        default="manual",
    )
    color = fields.Selection(
        [item for item in TRAFFIC_LIGHT_SELECTION if item[0] in MANUAL_COLORS],
    )
    reason = fields.Text(required=True, help="E.g. the tender was lost.")

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group(
            "sale_service_order.group_service_order_traffic_light"
        )
        return super().default_get(fields_list)

    def action_confirm(self):
        self.ensure_one()
        order = self.order_id
        order._check_service_group("sale_service_order.group_service_order_traffic_light")
        order.check_access("write")
        labels = dict(self._fields["action"]._description_selection(self.env))
        if self.action == "manual":
            if not self.color:
                raise UserError(_("Choose the color."))
            vals = {"traffic_light_manual": self.color}
        elif self.action == "automatic":
            vals = {"traffic_light_manual": False, "service_not_renewed": False,
                    "service_not_renewed_reason": False}
        else:
            vals = {"service_not_renewed": True, "service_not_renewed_reason": self.reason}
        if not order.service_uses_traffic_light:
            raise UserError(_("%s doesn't take part in the traffic light.", order.name))
        # sudo: these fields are read-only for users; the special permission was checked above
        order.sudo().write(vals)
        order._service_notify_traffic_light()
        detail = labels[self.action]
        if self.action == "manual":
            colors = dict(self._fields["color"]._description_selection(self.env))
            detail = "%s: %s" % (detail, colors[self.color])
        order.message_post(
            body=Markup("%s<br/>%s") % (
                _("%(user)s changed the traffic light: %(detail)s.", user=self.env.user.name, detail=detail),
                _("Reason: %s", self.reason),
            )
        )
        return {"type": "ir.actions.act_window_close"}
