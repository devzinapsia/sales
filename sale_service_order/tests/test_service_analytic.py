from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceAnalytic(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plan = cls.env["account.analytic.plan"]
        cls.cc_plan = Plan.create({"name": "Cost centers (test)"})
        cls.unit_plan = Plan.create({"name": "Integral solutions (test)", "parent_id": cls.cc_plan.id})
        cls.line_plan = Plan.create({"name": "Integral cleaning (test)", "parent_id": cls.unit_plan.id})
        cls.company.service_cost_center_plan_id = cls.cc_plan
        cls.service_product.product_tmpl_id.service_business_line_id = cls.line_plan

    def _distribution_accounts(self, distribution):
        ids = set()
        for key in distribution or {}:
            ids.update(int(account_id) for account_id in key.split(","))
        return self.env["account.analytic.account"].browse(sorted(ids))

    def test_auto_create_off_keeps_empty(self):
        order = self._create_service_order()
        order.action_confirm()
        self.assertFalse(order.cost_center_account_id)
        self.assertTrue(order.project_id)  # the project is always created
        self.assertTrue(any("without cost center" in (b or "") or "sin centro de costos" in (b or "") for b in order.message_ids.mapped("body")))

    def test_cost_center_created_then_reused(self):
        self.company.service_cost_center_auto_create = True
        order = self._create_service_order()
        order.action_confirm()
        cost_center = order.cost_center_account_id
        self.assertEqual(cost_center.plan_id, self.line_plan)
        self.assertEqual(cost_center.partner_id, self.customer)
        second = self._create_service_order(start="2026-12-01", end="2027-11-30")
        second.action_confirm()
        self.assertEqual(second.cost_center_account_id, cost_center)
        self.assertNotEqual(second.project_id, order.project_id)

    def test_similar_account_is_proposed_not_duplicated(self):
        self.company.service_cost_center_auto_create = True
        similar = self.env["account.analytic.account"].create(
            {"name": "Hospital de Prueba", "plan_id": self.line_plan.id}
        )
        order = self._create_service_order()
        order.action_confirm()
        self.assertFalse(order.cost_center_account_id)
        self.assertTrue(any(similar.name in (b or "") for b in order.message_ids.mapped("body")))
        self.assertEqual(
            self.env["account.analytic.account"].search_count([("plan_id", "=", self.line_plan.id)]), 1
        )

    def test_project_and_cost_center_reach_the_invoice(self):
        self.company.service_cost_center_auto_create = True
        order = self._create_service_order()
        order.action_confirm()
        project_account = order.project_id.account_id
        self.assertTrue(project_account)
        expected = project_account | order.cost_center_account_id
        for line in order.order_line:
            self.assertEqual(self._distribution_accounts(line.analytic_distribution), expected)
        period = order.service_period_ids[0]
        invoice = order._create_service_invoices({period: period.amount_cap})
        self.assertEqual(
            self._distribution_accounts(invoice.invoice_line_ids.analytic_distribution), expected
        )

    def test_amend_changes_cost_center_for_new_invoices(self):
        self.company.service_cost_center_auto_create = True
        order = self._create_service_order()
        order.action_confirm()
        old = order.cost_center_account_id
        first, second = order.service_period_ids.sorted("date_from")[:2]
        posted = order._create_service_invoices({first: first.amount_cap})
        new = self.env["account.analytic.account"].create(
            {"name": "Other cost center", "plan_id": self.line_plan.id, "partner_id": self.customer.id}
        )
        wizard = self.env["sale.service.order.amend.wizard"].create(
            {"order_id": order.id, "operation": "cost_center", "new_cost_center_id": new.id,
             "reason": "Wrong business line"}
        )
        wizard.action_confirm()
        self.assertEqual(order.cost_center_account_id, new)
        project_account = order.project_id.account_id
        for line in order.order_line:
            self.assertEqual(self._distribution_accounts(line.analytic_distribution), project_account | new)
        self.assertIn(old, self._distribution_accounts(posted.invoice_line_ids.analytic_distribution))
        invoice = order._create_service_invoices({second: second.amount_cap})
        self.assertEqual(
            self._distribution_accounts(invoice.invoice_line_ids.analytic_distribution), project_account | new
        )

    def test_service_set_after_confirm_completes_cost_center(self):
        """An order confirmed with a service without business line gets its cost center when
        the service is changed while it has no invoices; afterwards the service is locked."""
        self.company.service_cost_center_auto_create = True
        other = self.env["product.product"].create(
            {
                "name": "Service without business line",
                "type": "service",
                "sale_ok": True,
                "taxes_id": [Command.set(self.service_product.taxes_id.ids)],
            }
        )
        order = self._create_service_order(service_product_id=other.id)
        self.assertEqual(order.service_product_id, other)
        order.action_confirm()
        self.assertFalse(order.cost_center_account_id)
        order.with_user(self.user_create).service_product_id = self.service_product
        cost_center = order.cost_center_account_id
        self.assertEqual(cost_center.plan_id, self.line_plan)
        expected = order.project_id.account_id | cost_center
        for line in order.order_line:
            self.assertEqual(self._distribution_accounts(line.analytic_distribution), expected)
        period = order.service_period_ids[0]
        order._create_service_invoices({period: period.amount_cap})
        with self.assertRaises(AccessError):
            order.with_user(self.user_create).service_product_id = other

    def test_service_missing_can_be_set_after_invoicing(self):
        """An invoiced order confirmed without service (before it was required) can still get
        one, and its cost center with it."""
        self.company.service_cost_center_auto_create = True
        order = self._create_service_order()
        order.action_confirm()
        order.sudo().write({"service_product_id": False, "cost_center_account_id": False})
        period = order.service_period_ids[0]
        order._create_service_invoices({period: period.amount_cap})
        order.with_user(self.user_create).service_product_id = self.service_product
        self.assertEqual(order.cost_center_account_id.plan_id, self.line_plan)

    def test_cost_center_proposed_before_confirming(self):
        account = self.env["account.analytic.account"].create(
            {"name": "Hospital de Prueba (CC)", "plan_id": self.line_plan.id, "partner_id": self.customer.id}
        )
        order = self._create_service_order()
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.cost_center_account_id, account)
