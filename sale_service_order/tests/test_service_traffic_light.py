from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceTrafficLight(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env["sale.order"])
        cls.user_traffic = new_test_user(
            cls.env, login="so_traffic",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_traffic_light",
            company_id=cls.company.id,
        )

    def _order_ending_in(self, days, **vals):
        start = self.today - timedelta(days=200)
        order = self._create_service_order(
            start=start, end=self.today + timedelta(days=days), user_id=self.env.user.id, **vals
        )
        order.action_confirm()
        return order

    def _todo_count(self, order):
        return len(order.activity_ids.filtered(lambda a: order.name in (a.summary or "")))

    def test_colors_by_thresholds(self):
        self.assertEqual(self._order_ending_in(90).traffic_light, "green")
        self.assertEqual(self._order_ending_in(60).traffic_light, "yellow")
        self.assertEqual(self._order_ending_in(30).traffic_light, "red")
        self.assertEqual(self._order_ending_in(-1).traffic_light, "expired")
        self.company.service_traffic_yellow_days = 100
        self.assertEqual(self._order_ending_in(90).traffic_light, "yellow")

    def test_cron_notifies_each_change_once(self):
        self.company.service_unbilled_alert_months = 0  # only traffic light activities here
        order = self._order_ending_in(45)
        self.env["sale.order"]._cron_service_order_alerts()
        self.assertEqual(order.traffic_light_notified, "yellow")
        self.assertEqual(self._todo_count(order), 1)
        self.env["sale.order"]._cron_service_order_alerts()
        self.assertEqual(self._todo_count(order), 1)  # idempotent
        order.sudo().service_end_date = self.today + timedelta(days=10)
        self.env["sale.order"]._cron_service_order_alerts()
        self.assertEqual(order.traffic_light, "red")
        # The red alert replaces the yellow one
        self.assertEqual(self._todo_count(order), 1)

    def test_extension_takes_order_out(self):
        self.company.service_unbilled_alert_months = 0  # only traffic light activities here
        original = self._order_ending_in(20)
        self.assertEqual(original.traffic_light, "red")
        extension = self._create_service_order(
            order_type=self.type_extension,
            start=self.today + timedelta(days=21),
            end=self.today + timedelta(days=385),
            linked_order_id=original.id,
        )
        self.env["sale.order"]._cron_service_order_alerts()
        self.assertEqual(self._todo_count(original), 1)
        extension.action_confirm()
        self.assertEqual(original.traffic_light, "renewed")
        # Renewed: its traffic light alert goes away
        self.assertEqual(self._todo_count(original), 0)
        self.assertEqual(extension.traffic_light, "green")

    def test_redetermination_not_followed(self):
        original = self._order_ending_in(20)
        redetermination = self._order_ending_in(
            20, service_order_type_id=self.type_redetermination.id, linked_order_id=original.id
        )
        self.assertEqual(redetermination.traffic_light, "none")
        self.assertEqual(original.traffic_light, "red")

    def test_not_renewed_and_manual_need_permission(self):
        order = self._order_ending_in(-10)
        with self.assertRaises(AccessError):
            self.env["sale.service.order.traffic.wizard"].with_user(self.user_plain).create(
                {"order_id": order.id, "action": "not_renewed", "reason": "Tender lost"}
            )
        wizard = self.env["sale.service.order.traffic.wizard"].with_user(self.user_traffic).create(
            {"order_id": order.id, "action": "not_renewed", "reason": "Tender lost"}
        )
        wizard.action_confirm()
        self.assertTrue(order.service_not_renewed)
        self.assertEqual(order.traffic_light, "not_renewed")
        self.assertIn("Tender lost", order.message_ids[0].body)
        with self.assertRaises(AccessError):
            order.with_user(self.user_plain).action_service_traffic_light()

    def test_unbilled_alert(self):
        order = self._order_ending_in(200)
        self.env["sale.order"]._cron_service_order_alerts()
        self.assertTrue(order.service_unbilled_alert)
        self.assertTrue(order.service_problem)
