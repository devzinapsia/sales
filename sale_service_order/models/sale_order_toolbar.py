from odoo import api, models

# Views of the Service orders menu
SERVICE_ORDER_VIEWS = (
    "sale_service_order.view_order_list_service_order",
    "sale_service_order.view_order_form_service_order",
)
# Sales actions that still make sense on a service order. The rest (send, share, payment
# link, pro-forma, standard invoicing, quotation reports...) skip the service order rules
# or don't fit a contract, so an allow-list keeps out the ones added later by other modules.
SERVICE_ORDER_ALLOWED_ACTIONS = {
    "sale.action_mass_cancel_orders",
    "sale.mail_followers_edit_action_from_sale",
}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options)
        service_view_ids = {
            view.id
            for view in (self.env.ref(xmlid, raise_if_not_found=False) for xmlid in SERVICE_ORDER_VIEWS)
            if view
        }
        for view in result["views"].values():
            if view.get("id") in service_view_ids and view.get("toolbar"):
                view["toolbar"] = self._service_order_toolbar(view["toolbar"])
        return result

    @api.model
    def _service_order_toolbar(self, toolbar):
        """Keep only the allowed sales actions and the actions of the service order modules."""
        action_ids = {action["id"] for actions in toolbar.values() for action in actions}
        # sudo: read-only lookup of the external ids of actions the user already got
        xmlids = {
            data.res_id: data.complete_name
            for data in self.env["ir.model.data"].sudo().search(
                [("model", "=like", "ir.actions.%"), ("res_id", "in", list(action_ids))]
            )
        }
        return {
            key: [action for action in actions if self._service_order_action_allowed(xmlids.get(action["id"]))]
            for key, actions in toolbar.items()
        }

    @api.model
    def _service_order_action_allowed(self, xmlid):
        if not xmlid:
            return False
        return xmlid in SERVICE_ORDER_ALLOWED_ACTIONS or "service_order" in xmlid.split(".")[0]
