from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import Form, new_test_user, tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServicePeriod(ServiceOrderCommon):
    def _close_from(self, order, period, user=None):
        wizard_model = self.env["sale.service.order.close.wizard"]
        if user:
            wizard_model = wizard_model.with_user(user)
        wizard = wizard_model.create(
            {"order_id": order.id, "date_from": period.date_from, "reason": "Final order arrived"}
        )
        wizard.action_confirm()

    def test_periods_generated_on_confirm(self):
        order = self._create_service_order()
        self.assertFalse(order.service_period_ids)
        order.action_confirm()
        periods = order.service_period_ids
        self.assertEqual(len(periods), 48)  # 24 months x 2 items
        first = periods.filtered(
            lambda p: p.order_line_id == order.order_line[0] and p.date_from == date(2024, 12, 1)
        )
        self.assertEqual(first.date_to, date(2024, 12, 31))
        self.assertAlmostEqual(first.amount_cap, 61826341.50, places=2)
        self.assertEqual(first.state, "pending_delivery")
        # Idempotent: running it again creates nothing
        self.assertFalse(order._generate_service_periods())
        self.assertEqual(len(order.service_period_ids), 48)

    def test_periods_clipped_by_validity(self):
        order = self._create_service_order(start="2026-01-15", end="2026-03-14")
        order.order_line[1].unlink()
        order.action_confirm()
        periods = order.service_period_ids.sorted("date_from")
        self.assertEqual(
            [(p.date_from, p.date_to) for p in periods],
            [
                (date(2026, 1, 15), date(2026, 1, 31)),
                (date(2026, 2, 1), date(2026, 2, 28)),
                (date(2026, 3, 1), date(2026, 3, 14)),
            ],
        )

    def test_periodicity(self):
        order = self._create_service_order(
            start="2026-01-01", end="2026-12-31", billing_periodicity="3"
        )
        order.order_line[1].unlink()
        order.action_confirm()
        periods = order.service_period_ids.sorted("date_from")
        self.assertEqual(len(periods), 4)
        self.assertEqual(periods[0].date_to, date(2026, 3, 31))
        self.assertEqual(periods.mapped("months"), [3, 3, 3, 3])
        self.assertAlmostEqual(periods[0].amount_cap, 61826341.50 * 3, places=2)

    def test_redetermination_needs_no_delivery(self):
        original = self._create_service_order()
        original.action_confirm()
        redetermination = self._create_service_order(
            order_type=self.type_redetermination, linked_order_id=original.id
        )
        redetermination.action_confirm()
        self.assertEqual(set(redetermination.service_period_ids.mapped("state")), {"pending_invoice"})
        # A redetermination doesn't renew the order it adjusts
        self.assertFalse(original.service_renewed)

    def test_extension_renews_linked_order(self):
        original = self._create_service_order()
        original.action_confirm()
        extension = self._create_service_order(
            order_type=self.type_extension,
            start="2026-12-01",
            end="2027-11-30",
            linked_order_id=original.id,
        )
        self.assertFalse(original.service_renewed)
        extension.action_confirm()
        self.assertTrue(original.service_renewed)

    def test_problem_periods(self):
        order = self._create_service_order(start="2024-12-01", end="2026-11-30")
        order.action_confirm()
        past = order.service_period_ids.filtered(lambda p: p.date_from == date(2024, 12, 1))
        self.assertTrue(all(past.mapped("is_problem")))
        self.assertTrue(order.service_problem)

    def test_close_from_period(self):
        order = self._create_service_order(
            order_type=self.type_extension, linked_order_ref="100-0001-OC24",
            start="2026-12-01", end="2027-11-30",
        )
        order.action_confirm()
        line = order.order_line[0]
        march = line.service_period_ids.filtered(lambda p: p.date_from == date(2027, 3, 1))
        closer = new_test_user(
            self.env, login="so_closer",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_close",
            company_id=self.company.id,
        )
        with self.assertRaises(AccessError):
            self._close_from(order, march, user=self.user_plain)
        self._close_from(order, march, user=closer)
        closed = order.service_period_ids.filtered("closed")
        self.assertEqual(len(closed), 18)  # 9 months x 2 items
        self.assertEqual(set(closed.mapped("state")), {"closed"})
        self.assertEqual(order.service_closed_from, date(2027, 3, 1))
        self.assertIn("Final order arrived", order.message_ids[0].body)
        # Closed in the future: followed until the day before the closing month
        self.assertNotEqual(order.traffic_light, "closed")
        order.service_closed_from = date(2020, 1, 1)
        self.assertEqual(order.traffic_light, "closed")

    def test_mark_outside_the_order(self):
        order = self._create_service_order()
        order.action_confirm()
        period = order.service_period_ids.filtered(
            lambda p: p.order_line_id == order.order_line[0] and p.date_from == date(2024, 12, 1)
        )
        with self.assertRaises(AccessError):
            period.with_user(self.user_plain).action_mark_outside()
        marker = new_test_user(
            self.env, login="so_outside",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_outside",
            company_id=self.company.id,
        )
        action = period.with_user(marker).action_mark_outside()
        wizard_form = Form(
            self.env[action["res_model"]].with_user(marker).with_context(action["context"])
        )
        with wizard_form.line_ids.edit(0) as wizard_line:
            self.assertAlmostEqual(wizard_line.outside_amount, period.amount_cap, places=2)
            self.assertTrue(wizard_line.outside_delivered)
        wizard_form.outside_reference = "FA 0002-00001234"
        wizard_form.reason = "Invoiced by hand before loading the order"
        wizard_form.save().action_confirm()
        self.assertEqual(period.state, "invoiced_outside")
        self.assertFalse(period.is_problem)
        # From the order: every pending period up to a month, each with its own balance
        action = order.with_user(marker).action_service_mark_outside()
        wizard_form = Form(
            self.env[action["res_model"]].with_user(marker).with_context(action["context"])
        )
        wizard_form.date_to = date(2025, 2, 10)
        # Item 2 of 12/2024, and both items of 01/2025 and 02/2025
        self.assertEqual(len(wizard_form.line_ids), 5)
        wizard_form.reason = "Invoiced by hand"
        wizard_form.save().action_confirm()
        marked = order.service_period_ids.filtered(lambda p: p.date_from <= date(2025, 2, 1))
        self.assertEqual(set(marked.mapped("state")), {"invoiced_outside"})
        self.assertEqual(
            sorted(set(marked.mapped("outside_amount"))),
            sorted(set(marked.mapped("amount_cap"))),
        )
        self.assertAlmostEqual(period.balance, 0.0, places=2)
        self.assertTrue(any("FA 0002-00001234" in b for b in order.message_ids.mapped("body")))

    def test_periods_readonly_for_users(self):
        order = self._create_service_order()
        order.action_confirm()
        period = order.service_period_ids[0]
        with self.assertRaises(AccessError):
            period.with_user(self.user_create).write({"outside_amount": 1.0})
