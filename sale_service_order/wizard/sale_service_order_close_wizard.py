from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleServiceOrderCloseWizard(models.TransientModel):
    _name = "sale.service.order.close.wizard"
    _description = "Close a service order from a period"

    order_id = fields.Many2one("sale.order", string="Service order", required=True, readonly=True)
    period_id = fields.Many2one(
        "sale.service.order.period",
        string="Close from the period",
        required=True,
        domain="[('order_id', '=', order_id), ('closed', '=', False)]",
        help="This period and the following ones are closed, unless they already have "
        "invoices of the order: those stay as they are.",
    )
    reason = fields.Text(required=True, help="E.g. the final order 103-4509-OC26 starts in this month.")

    @api.model
    def default_get(self, fields_list):
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_close")
        return super().default_get(fields_list)

    def action_confirm(self):
        self.ensure_one()
        order = self.order_id
        order._check_service_group("sale_service_order.group_service_order_close")
        order.check_access("write")
        date_from = self.period_id.date_from
        to_close = order.service_period_ids.filtered(
            lambda p: p.date_from >= date_from and not p.closed and not p._get_invoiced_in_order()
        )
        if not to_close:
            raise UserError(_("There are no pending periods to close from that period."))
        # sudo: periods are read-only system records; the permission was checked above
        to_close.sudo().write({"closed": True})
        order.sudo().service_closed_from = date_from
        order.message_post(
            body=Markup("%s<br/>%s") % (
                _(
                    "%(user)s closed the order from %(month)s: %(count)s pending periods were "
                    "discarded, the periods already invoiced stay as they are.",
                    user=self.env.user.name,
                    month=date_from.strftime("%m/%Y"),
                    count=len(to_close),
                ),
                _("Reason: %s", self.reason),
            )
        )
        return {"type": "ir.actions.act_window_close"}
