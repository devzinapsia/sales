from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    @api.onchange("partner_id", "picking_type_id", "scheduled_date")
    def _onchange_service_order_project(self):
        if not self.project_id:
            self.project_id = self._get_service_order_project()

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)
        for picking in pickings.filtered(lambda p: not p.project_id):
            project = picking._get_service_order_project()
            if project:
                picking.project_id = project
        return pickings

    def _get_service_order_project(self):
        """Project of the service order in force at the destination place of service.

        Only for operation types with analytic costs, whose moves take the analytic
        distribution of the project (project_stock_account): the supplies shipped to the
        place are then charged to the cost center of the order. Nothing is proposed when no
        order or more than one order (e.g. two business lines at the same hospital) is in
        force at the place on the scheduled date: the user picks the project."""
        self.ensure_one()
        place = self.partner_id
        if not (place and place.is_service_location and self.picking_type_id.analytic_costs):
            return self.env["project.project"]
        date = fields.Date.to_date(self.scheduled_date) or fields.Date.context_today(self)
        # sudo: warehouse users usually can't read service orders; only the project of the
        # order in force is read, to set it on the shipment
        lines = self.env["sale.order.line"].sudo().search(
            [
                ("service_location_id", "=", place.id),
                ("order_id.is_service_order", "=", True),
                ("order_id.state", "=", "sale"),
                ("order_id.company_id", "=", self.company_id.id),
                ("order_id.service_start_date", "<=", date),
                ("order_id.service_end_date", ">=", date),
            ]
        )
        orders = lines.order_id.filtered(
            lambda o: not o.service_closed_from or o.service_closed_from > date
        )
        projects = orders.project_id
        if len(projects) != 1:
            return self.env["project.project"]
        return projects.sudo(False)
