from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    service_project_ids = fields.Many2many(
        "project.project",
        compute="_compute_service_project",
        string="Projects of the service orders in force",
        help="Projects of the service orders in force at the destination place of service "
        "on the scheduled date. When there are any, only these can be chosen.",
    )
    service_project_warning = fields.Char(
        compute="_compute_service_project",
        string="Project warning",
    )

    @api.depends(
        "partner_id", "picking_type_id", "scheduled_date", "company_id", "project_id", "state"
    )
    def _compute_service_project(self):
        for picking in self:
            projects = picking._get_service_order_projects()
            picking.service_project_ids = projects
            picking.service_project_warning = picking._get_service_project_warning(projects)

    def _get_service_project_warning(self, projects):
        """Non-blocking notice shown when the project of the shipment is not certain."""
        self.ensure_one()
        partner = self.partner_id
        if (
            not partner
            or not self.picking_type_id.analytic_costs
            or self.state in ("done", "cancel")
        ):
            return False
        if not partner.is_service_location:
            return self.env._(
                "The delivery address is not a place of service: choose the place, so the "
                "project of its service order is proposed."
            )
        if len(projects) == 1 and self.project_id == projects:
            return False
        if not projects:
            if self.project_id:
                return False
            return self.env._(
                "There is no service order in force at %(place)s on the scheduled date: "
                "choose the project in Additional info.",
                place=partner.display_name,
            )
        if self.project_id in projects:
            return False
        if self.project_id:
            return self.env._(
                "The project is not one of the service orders in force at %(place)s.",
                place=partner.display_name,
            )
        return self.env._(
            "There are %(count)s service orders in force at %(place)s: choose the project in "
            "Additional info.",
            count=len(projects),
            place=partner.display_name,
        )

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
        """Project to propose: only when exactly one service order is in force."""
        projects = self._get_service_order_projects()
        return projects if len(projects) == 1 else self.env["project.project"]

    def _get_service_order_projects(self):
        """Projects of the service orders in force at the destination place of service.

        Only for operation types with analytic costs, whose moves take the analytic
        distribution of the project (project_stock_account): the supplies shipped to the
        place are then charged to the project and the cost center of the order. More than
        one order can be in force (e.g. two business lines at the same hospital): then
        nothing is proposed and the user picks among them."""
        self.ensure_one()
        place = self.partner_id
        if not (place and place.is_service_location and self.picking_type_id.analytic_costs):
            return self.env["project.project"]
        date = fields.Date.to_date(self.scheduled_date) or fields.Date.context_today(self)
        # sudo: warehouse users usually can't read service orders; only the projects of the
        # orders in force are read, to offer them on the shipment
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
        return orders.project_id.sudo(False)
