from odoo import fields
from odoo.tests import tagged

from odoo.addons.sale_service_order.tests.common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceProjectStock(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.picking_type = cls.env["stock.picking.type"].create(
            {
                "name": "Supplies to services (test)",
                "code": "outgoing",
                "sequence_code": "SRVT",
                "warehouse_id": cls.warehouse.id,
                "company_id": cls.company.id,
                "default_location_src_id": cls.warehouse.lot_stock_id.id,
                "default_location_dest_id": cls.env.ref("stock.stock_location_customers").id,
                "analytic_costs": True,
            }
        )
        cls.order = cls._create_service_order(start="2025-01-01", end="2027-12-31")
        cls.order.action_confirm()

    def _create_picking(self, partner=None, date="2026-06-15", picking_type=None):
        picking_type = picking_type or self.picking_type
        return self.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "partner_id": (partner or self.place).id,
                "scheduled_date": fields.Datetime.to_datetime(date),
                "location_id": picking_type.default_location_src_id.id,
                "location_dest_id": picking_type.default_location_dest_id.id,
            }
        )

    def test_project_of_order_in_force_is_proposed(self):
        self.assertTrue(self.order.project_id)
        picking = self._create_picking()
        self.assertEqual(picking.project_id, self.order.project_id)

    def test_nothing_outside_the_order_dates(self):
        self.assertFalse(self._create_picking(date="2028-02-01").project_id)

    def test_nothing_after_closing(self):
        self.order.service_closed_from = fields.Date.to_date("2026-03-01")
        self.assertFalse(self._create_picking(date="2026-06-15").project_id)

    def test_nothing_without_analytic_costs(self):
        self.picking_type.analytic_costs = False
        self.assertFalse(self._create_picking().project_id)

    def test_nothing_when_two_orders_in_force(self):
        other = self._create_service_order(start="2026-01-01", end="2026-12-31")
        other.action_confirm()
        self.assertNotEqual(other.project_id, self.order.project_id)
        self.assertFalse(self._create_picking().project_id)

    def test_project_set_by_user_is_kept(self):
        project = self.env["project.project"].create({"name": "Manual (test)"})
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": self.picking_type.id,
                "partner_id": self.place.id,
                "project_id": project.id,
                "location_id": self.picking_type.default_location_src_id.id,
                "location_dest_id": self.picking_type.default_location_dest_id.id,
            }
        )
        self.assertEqual(picking.project_id, project)

    def test_not_a_place_of_service(self):
        self.assertFalse(self._create_picking(partner=self.customer).project_id)

    def test_candidates_and_warning_with_two_orders(self):
        other = self._create_service_order(start="2026-01-01", end="2026-12-31")
        other.action_confirm()
        picking = self._create_picking()
        self.assertEqual(picking.service_project_ids, self.order.project_id | other.project_id)
        self.assertIn("2", picking.service_project_warning)
        picking.project_id = other.project_id
        self.assertFalse(picking.service_project_warning)
        picking.project_id = self.env["project.project"].create({"name": "Other (test)"})
        self.assertTrue(picking.service_project_warning)

    def test_warning_when_no_order_in_force(self):
        picking = self._create_picking(date="2028-02-01")
        self.assertFalse(picking.service_project_ids)
        self.assertTrue(picking.service_project_warning)
        picking.project_id = self.env["project.project"].create({"name": "Manual (test)"})
        self.assertFalse(picking.service_project_warning)

    def test_no_warning_with_the_proposed_project(self):
        picking = self._create_picking()
        self.assertEqual(picking.service_project_ids, self.order.project_id)
        self.assertFalse(picking.service_project_warning)

    def test_warning_when_address_is_not_a_place(self):
        self.assertTrue(self._create_picking(partner=self.customer).service_project_warning)

    def test_no_warning_without_analytic_costs(self):
        self.picking_type.analytic_costs = False
        self.assertFalse(self._create_picking(partner=self.customer).service_project_warning)
