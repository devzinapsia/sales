from datetime import date

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServicePermissions(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_amend = new_test_user(
            cls.env, login="so_amend",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_amend",
            company_id=cls.company.id,
        )
        cls.user_dates = new_test_user(
            cls.env, login="so_dates",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_dates",
            company_id=cls.company.id,
        )
        cls.order = cls._create_service_order()
        cls.order.action_confirm()
        cls.first_period = cls.order.service_period_ids.filtered(
            lambda p: p.order_line_id == cls.order.order_line[0] and p.date_from == date(2024, 12, 1)
        )

    def _invoice_first_period(self):
        invoice = self.order._create_service_invoices({self.first_period: self.first_period.amount_cap})
        invoice.action_post()
        return invoice

    def _amend(self, user, **vals):
        values = {"order_id": self.order.id, "addendum_ref": "Addendum 1", "reason": "Customer request"}
        values.update(vals)
        wizard = self.env["sale.service.order.amend.wizard"].with_user(user).create(values)
        wizard.action_confirm()

    def test_confirm_needs_create_permission(self):
        draft = self._create_service_order(start="2026-12-01", end="2027-11-30")
        with self.assertRaises(AccessError):
            draft.with_user(self.user_plain).action_confirm()
        draft.with_user(self.user_create).action_confirm()
        self.assertEqual(draft.state, "sale")

    def test_edit_before_invoices_needs_contract_permission(self):
        line = self.order.order_line[1]
        with self.assertRaises(AccessError):
            line.with_user(self.user_plain).price_unit = 100.0
        line.with_user(self.user_create).price_unit = 18600000.0
        self.assertEqual(line.price_unit, 18600000.0)

    def test_invoiced_order_is_locked(self):
        self._invoice_first_period()
        self.assertTrue(self.order.service_has_invoices)
        line = self.order.order_line[0]
        with self.assertRaises(AccessError):
            line.with_user(self.user_create).price_unit = 1.0
        # Core sales already refuses deleting lines of a confirmed order
        with self.assertRaises(UserError):  # AccessError is a UserError too
            line.with_user(self.user_create).unlink()
        with self.assertRaises(AccessError):
            self.order.with_user(self.user_create).write(
                {"order_line": [Command.create({"product_id": self.service_product.id,
                                                "service_location_id": self.place.id,
                                                "price_unit": 5.0})]}
            )

    def test_validity_needs_dates_permission(self):
        with self.assertRaises(AccessError):
            self.order.with_user(self.user_plain).service_end_date = date(2027, 11, 30)
        # Without invoices the validity is one more contract term
        self.order.with_user(self.user_create).service_end_date = date(2027, 11, 30)
        self.assertEqual(self.order.service_months, 36)
        self._invoice_first_period()
        with self.assertRaises(AccessError):
            self.order.with_user(self.user_create).service_end_date = date(2027, 10, 31)
        self.order.with_user(self.user_dates).service_end_date = date(2027, 11, 30)
        self.assertEqual(self.order.service_months, 36)
        self.assertEqual(self.order.order_line.mapped("product_uom_qty"), [36.0, 36.0])
        self.assertEqual(len(self.order.service_period_ids), 72)
        self.order.with_user(self.user_dates).service_end_date = date(2026, 11, 30)
        self.assertEqual(len(self.order.service_period_ids), 48)

    def test_amend_price_affects_pending_periods_only(self):
        self._invoice_first_period()
        with self.assertRaises(AccessError):
            self._amend(self.user_create, operation="price", line_id=self.order.order_line[0].id, new_price=1.0)
        old_cap = self.first_period.amount_cap
        self._amend(self.user_amend, operation="price", line_id=self.order.order_line[0].id,
                    new_price=65000000.0)
        self.assertEqual(self.first_period.amount_cap, old_cap)  # invoiced: unchanged
        pending = self.order.order_line[0].service_period_ids - self.first_period
        self.assertEqual(set(pending.mapped("amount_cap")), {65000000.0})
        self.assertIn("Addendum 1", self.order.message_ids[0].body)
        self.assertIn("Customer request", self.order.message_ids[0].body)

    def test_amend_cannot_go_below_invoiced(self):
        self._invoice_first_period()
        with self.assertRaises(UserError):
            self._amend(self.user_amend, operation="price", line_id=self.order.order_line[0].id,
                        new_price=1000.0)

    def test_amend_cut_and_add(self):
        self._invoice_first_period()
        line = self.order.order_line[0]
        self._amend(self.user_amend, operation="cut", line_id=line.id)
        self.assertTrue(line.service_cut)
        self.assertEqual(line.product_uom_qty, 1.0)
        self.assertEqual(len(line.service_period_ids.filtered("closed")), 23)
        new_place = self.env["res.partner"].create(
            {"name": "Hospital de Prueba - Anexo", "parent_id": self.customer.id,
             "type": "delivery", "is_service_location": True}
        )
        self._amend(self.user_amend, operation="add", add_item_number="3", add_location_id=new_place.id,
                    add_price=1000.0,
                    effective_date=date(2026, 6, 15))
        new_line = self.order.order_line.filtered(lambda l: l.service_location_id == new_place)
        self.assertEqual(new_line.service_date_from, date(2026, 6, 1))
        self.assertEqual(new_line.product_uom_qty, 6.0)
        self.assertEqual(len(new_line.service_period_ids), 6)

    def test_dashboard_counts(self):
        alerts = self.env["sale.service.order.alert"].search([("company_id", "=", self.company.id)])
        by_alert = {a.alert: a.record_count for a in alerts}
        self.assertEqual(len(by_alert), 10)
        self.assertGreaterEqual(by_alert["pending_delivery"], 2)  # this order's past months
        action = alerts.filtered(lambda a: a.alert == "pending_delivery").action_open()
        self.assertEqual(action["res_model"], "sale.service.order.period")
        self.assertIn(("company_id", "=", self.company.id), action["domain"])

    def test_readonly_user_cannot_act(self):
        reader = new_test_user(
            self.env, login="so_reader",
            groups="sale_service_order.group_service_order_readonly",
            company_id=self.company.id,
        )
        self.assertEqual(self.order.with_user(reader).name, self.order.name)
        with self.assertRaises(AccessError):
            self.order.with_user(reader).action_generate_service_deliveries()
        with self.assertRaises(AccessError):
            self.order.with_user(reader).write({"note": "x"})

    def test_multi_company_isolation(self):
        other_company = self.env["res.company"].search([("id", "!=", self.company.id)], limit=1)
        if not other_company:
            other_company = self.env["res.company"].create({"name": "Other company (test)"})
        outsider = new_test_user(
            self.env, login="so_outsider",
            groups="sale_service_order.group_service_order_supervisor",
            company_id=other_company.id,
            company_ids=[Command.set(other_company.ids)],
        )
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        Period = self.env["sale.service.order.period"].with_user(outsider)
        self.assertFalse(Period.search([("order_id", "=", self.order.id)]))
        self.assertFalse(
            self.env["sale.service.delivery"].with_user(outsider).search([("id", "=", delivery.id)])
        )
        with self.assertRaises(AccessError):
            self.first_period.with_user(outsider).read(["amount_cap"])
        with self.assertRaises(AccessError):
            delivery.with_user(outsider).read(["name"])
        self.assertFalse(
            self.env["sale.service.order.alert"].with_user(outsider).search(
                [("company_id", "=", self.company.id)]
            )
        )
