from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    service_cost_center_plan_id = fields.Many2one(
        related="company_id.service_cost_center_plan_id",
        string="Cost center plan",
    )
    cost_center_account_id = fields.Many2one(
        "account.analytic.account",
        string="Cost center",
        compute="_compute_cost_center_account_id",
        store=True,
        readonly=False,
        precompute=True,
        tracking=True,
        copy=True,
        check_company=True,
        domain="[('root_plan_id', '=', service_cost_center_plan_id), "
        "('company_id', 'in', [company_id, False])]",
        help="Permanent business relation with the customer within a business line. Proposed "
        "from the customer and the business line of the service (the cost center account "
        "linked to the customer); if there is none, it is created when the order is confirmed "
        "(when automatic creation is enabled). It can be chosen by hand.",
    )

    service_cost_center_auto_create = fields.Boolean(
        related="company_id.service_cost_center_auto_create",
    )

    @api.depends("partner_id", "service_product_id", "linked_order_id")
    def _compute_cost_center_account_id(self):
        for order in self:
            if order.state == "sale" or not order.is_service_order:
                continue
            # An extension, expansion or redetermination keeps the cost center of the
            # order it links (same customer)
            linked = order.linked_order_id
            account = (
                linked.cost_center_account_id
                if linked.cost_center_account_id
                and linked.partner_id.commercial_partner_id == order.partner_id.commercial_partner_id
                else order._service_existing_cost_center()
            )
            if account or not order.cost_center_account_id:
                order.cost_center_account_id = account

    def action_confirm(self):
        missing = self.filtered(
            lambda o: o.is_service_order
            and o.company_id.service_cost_center_required
            and not o.cost_center_account_id
        )
        if missing:
            raise UserError(
                _(
                    "Set the cost center of %(orders)s before confirming.",
                    orders=", ".join(missing.mapped("name")),
                )
            )
        res = super().action_confirm()
        self.filtered("is_service_order")._service_setup_analytics()
        return res

    def write(self, vals):
        res = super().write(vals)
        if "service_product_id" in vals:
            # The service (and so its business line) can still be set or changed on a
            # confirmed order without invoices: complete its cost center then
            self.filtered(
                lambda o: o.is_service_order and o.state == "sale"
            )._service_setup_analytics()
        return res

    # === BUSINESS METHODS === #

    def _service_setup_analytics(self):
        """Cost center and project of each confirmed service order. The project analytic
        account carries the cost center in its plan column, so sale_project spreads
        "project + cost center" on the order lines and from there on the invoices."""
        for order in self:
            if not order.cost_center_account_id:
                order._service_find_or_create_cost_center()
            if not order.cost_center_account_id:
                order.message_post(
                    body=_(
                        "Confirmed without cost center: its invoices won't carry the customer's "
                        "cost center. Create it in Accounting (analytic account in the business "
                        "line plan, with the customer) and set it on the order."
                    )
                )
            if not order.project_id:
                order._service_create_project()
            else:
                order._service_project_set_cost_center()

    def _service_existing_cost_center(self):
        """Cost center account of the customer in the business line of the service."""
        self.ensure_one()
        company = self.company_id
        line_plan = self.service_product_id.product_tmpl_id.service_business_line_id
        customer = self.partner_id.commercial_partner_id
        if not company.service_cost_center_plan_id or not line_plan or not customer:
            return self.env["account.analytic.account"]
        # sudo: analytic accounts are accounting configuration the contract user may not
        # read; the search is limited to the business line plan of the service
        account = self.env["account.analytic.account"].sudo().search(
            [
                ("plan_id", "=", line_plan.id),
                ("partner_id", "=", customer.id),
                ("company_id", "in", [company.id, False]),
            ],
            limit=1,
        )
        return account.sudo(False)

    def _service_find_or_create_cost_center(self):
        self.ensure_one()
        company = self.company_id
        plan = company.service_cost_center_plan_id
        # sudo: analytic plans are accounting configuration the contract user may not read;
        # only the name of the business line is used
        line_plan = self.service_product_id.product_tmpl_id.service_business_line_id.sudo()
        customer = self.partner_id.commercial_partner_id
        if not plan or not line_plan:
            return
        Account = self.env["account.analytic.account"].sudo()
        account = self._service_existing_cost_center()
        if account:
            self.cost_center_account_id = account
            return
        if not company.service_cost_center_auto_create:
            return
        similar = self._service_similar_cost_centers(plan, customer)
        if similar:
            self.message_post(
                body=_(
                    "No cost center is linked to %(customer)s in %(line)s, but these accounts "
                    "without customer look similar: %(accounts)s. Link the right one to the "
                    "customer and pick it on the order, instead of creating a duplicate.",
                    customer=customer.name,
                    line=line_plan.complete_name,
                    accounts=", ".join(similar.mapped("display_name")),
                )
            )
            return
        account = Account.create(
            {
                "name": customer.name,
                "plan_id": line_plan.id,
                "partner_id": customer.id,
                "company_id": company.id,
            }
        )
        self.cost_center_account_id = account
        self.message_post(
            body=_("Cost center %(account)s created for %(customer)s in %(line)s.",
                   account=account.display_name, customer=customer.name, line=line_plan.complete_name)
        )

    @api.model
    def _service_similar_cost_centers(self, plan, customer):
        # sudo: read-only lookup of cost center names in the configured plan, to propose
        # them in a message instead of creating a duplicate
        candidates = self.env["account.analytic.account"].sudo().search(
            [("root_plan_id", "=", plan.id), ("partner_id", "=", False)]
        )
        customer_name = (customer.name or "").strip().lower()
        if not customer_name:
            return candidates.browse()
        return candidates.filtered(
            lambda a: (a.name or "").strip().lower()
            and (
                (a.name or "").strip().lower() in customer_name
                or customer_name in (a.name or "").strip().lower()
            )
        )

    def _service_create_project(self):
        self.ensure_one()
        customer = self.partner_id.commercial_partner_id
        # sudo: contract users don't administer projects; the project of the order is a
        # bookkeeping object created once, at confirmation
        project = self.env["project.project"].sudo().create(
            {
                "name": "%s - %s" % (self.name, customer.name),
                "partner_id": customer.id,
                "company_id": self.company_id.id,
            }
        )
        if not project.account_id:
            project._create_analytic_account()
        self.project_id = project
        self._service_project_set_cost_center()

    def _service_project_set_cost_center(self, force=False):
        """Put the cost center in its plan column of the project, if still empty (or always,
        with force: the cost center was changed), and spread it on the order lines
        (sale_project adds the project accounts to them)."""
        self.ensure_one()
        # sudo: same bookkeeping project as above, written only in the cost center column
        project = self.project_id.sudo()
        account = self.cost_center_account_id
        if not project or not account:
            return
        column = account.sudo().root_plan_id._column_name()
        if column not in project._fields or (project[column] and not force):
            return
        project[column] = account
        # sudo: called directly, it runs with the rights of the user, who may not read the
        # analytic distribution models
        self.order_line.sudo()._compute_analytic_distribution()
