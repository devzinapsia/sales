from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceSettings(ServiceOrderCommon):
    def test_cost_center_required_to_confirm_not_to_save(self):
        self.company.service_cost_center_required = True
        order = self._create_service_order()
        self.assertFalse(order.cost_center_account_id)
        with self.assertRaises(UserError):
            order.action_confirm()
        self.assertEqual(order.state, "draft")
        plan = self.env["account.analytic.plan"].create({"name": "Cost centers (test)"})
        order.cost_center_account_id = self.env["account.analytic.account"].create(
            {"name": "Hospital de Prueba", "plan_id": plan.id}
        )
        order.action_confirm()
        self.assertEqual(order.state, "sale")

    def test_cost_center_not_required_by_default(self):
        order = self._create_service_order()
        order.action_confirm()
        self.assertEqual(order.state, "sale")

    def test_new_place_gets_consumption_account(self):
        account = self.env["account.account"].create(
            {"name": "Consumption in services (test)", "code": "599999", "account_type": "expense"}
        )
        self.company.service_location_account_id = account
        place = self.env["res.partner"].create(
            {
                "name": "Hospital de Prueba - Anexo",
                "parent_id": self.customer.id,
                "type": "delivery",
                "is_service_location": True,
            }
        )
        location = place.with_company(self.company).property_stock_customer
        self.assertEqual(location.location_id, self.parent_location)
        self.assertEqual(location.valuation_account_id, account)

    def test_existing_location_account_is_kept(self):
        account = self.env["account.account"].create(
            {"name": "Consumption in services (test)", "code": "599998", "account_type": "expense"}
        )
        other = self.env["account.account"].create(
            {"name": "Other expense (test)", "code": "599997", "account_type": "expense"}
        )
        location = self.place.with_company(self.company).property_stock_customer
        location.valuation_account_id = other
        self.company.service_location_account_id = account
        self.place.name = "Hospital de Prueba - Sede central (renamed)"
        self.assertEqual(location.valuation_account_id, other)
