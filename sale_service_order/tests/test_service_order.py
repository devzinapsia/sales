from datetime import date

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.sale_service_order.models.sale_order import service_months_between

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceOrder(ServiceOrderCommon):
    def test_service_months(self):
        self.assertEqual(service_months_between(date(2024, 12, 1), date(2026, 11, 30)), 24)
        self.assertEqual(service_months_between(date(2026, 12, 1), date(2027, 11, 30)), 12)
        self.assertEqual(service_months_between(date(2026, 1, 15), date(2026, 3, 14)), 2)
        self.assertEqual(service_months_between(date(2026, 1, 15), date(2026, 3, 31)), 3)
        self.assertEqual(service_months_between(date(2026, 3, 1), date(2026, 2, 1)), 0)

    def test_order_lines_months_and_totals(self):
        order = self._create_service_order()
        self.assertTrue(order.name.startswith("OS/"))
        self.assertEqual(order.service_months, 24)
        self.assertEqual(order.order_line.mapped("product_uom_qty"), [24.0, 24.0])
        # No rounding differences: total = months x monthly price, as in the purchase order
        self.assertAlmostEqual(order.amount_total, 1928981854.80, places=2)
        order.service_end_date = date(2025, 11, 30)
        self.assertEqual(order.order_line.mapped("product_uom_qty"), [12.0, 12.0])

    def test_defaults_from_order(self):
        order = self._create_service_order(delivery_text_default="{{servicio}} - {{periodo}}")
        self.assertEqual(order.partner_invoice_id, self.customer)
        default = "Servicio de limpieza hospitalaria en {{servicio}} - {{periodo}} - OC {{oc}}"
        self.assertEqual(order.invoice_text_default, default)
        self.assertEqual(
            self._create_service_order().delivery_text_default,
            "Servicio de limpieza hospitalaria en {{servicio}} - {{periodo}}",
        )
        line = order.order_line[0]
        self.assertEqual(line.invoice_text, default)
        self.assertEqual(line.delivery_text, "{{servicio}} - {{periodo}}")
        line.invoice_text = "Own text"
        order.invoice_text_default = "New default"
        self.assertEqual(line.invoice_text, "Own text")
        order.action_service_apply_texts()
        self.assertEqual(order.order_line.mapped("invoice_text"), ["New default", "New default"])

    def test_dates_constraint(self):
        with self.assertRaises(ValidationError):
            self._create_service_order(start="2026-12-01", end="2026-11-30")

    def test_extension_requires_linked_order(self):
        original = self._create_service_order()
        extension = self._create_service_order(
            order_type=self.type_extension, start="2026-12-01", end="2027-11-30"
        )
        with self.assertRaises(ValidationError):
            extension.action_confirm()
        extension.linked_order_ref = "100-0001-OC24"
        extension.action_confirm()
        self.assertEqual(extension.state, "sale")
        other = self._create_service_order(
            order_type=self.type_extension, start="2026-12-01", end="2027-11-30",
            linked_order_id=original.id,
        )
        other.action_confirm()
        self.assertIn(other, original.renewed_by_ids)

    def test_linked_order_proposes_file_and_procedure(self):
        original = self._create_service_order(file_ref="EX-2024-1", procedure_ref="LP 10/24")
        with Form(
            self.env["sale.order"].with_context(default_is_service_order=True),
            view="sale_service_order.view_order_form_service_order",
        ) as form:
            form.service_order_type_id = self.type_extension
            form.linked_order_id = original
            self.assertEqual(form.file_ref, "EX-2024-1")
            self.assertEqual(form.procedure_ref, "LP 10/24")
            self.assertEqual(form.partner_id, self.customer)
            self.assertEqual(form.service_product_id, self.service_product)
            # Still editable
            form.procedure_ref = "LP 99/26"
            self.assertEqual(form.procedure_ref, "LP 99/26")
            form.service_start_date = date(2026, 12, 1)
            form.service_end_date = date(2027, 11, 30)
        extension = form.record
        self.assertEqual(extension.file_ref, "EX-2024-1")
        self.assertEqual(extension.procedure_ref, "LP 99/26")

    def test_linked_order_proposes_texts_and_cost_center(self):
        """Even with the service chosen first, the linked order proposes its general texts
        and its cost center."""
        plan = self.env["account.analytic.plan"].create({"name": "CC test"})
        cost_center = self.env["account.analytic.account"].create(
            {"name": "Cliente - Limpieza", "plan_id": plan.id, "partner_id": self.customer.id}
        )
        original = self._create_service_order(
            invoice_text_default="Factura propia {{periodo}}",
            delivery_text_default="Remito propio {{periodo}}",
        )
        original.cost_center_account_id = cost_center
        with Form(
            self.env["sale.order"].with_context(default_is_service_order=True),
            view="sale_service_order.view_order_form_service_order",
        ) as form:
            form.partner_id = self.customer
            form.service_product_id = self.service_product
            form.service_order_type_id = self.type_extension
            form.linked_order_id = original
            self.assertEqual(form.invoice_text_default, "Factura propia {{periodo}}")
            self.assertEqual(form.delivery_text_default, "Remito propio {{periodo}}")
            self.assertEqual(form.cost_center_account_id, cost_center)
            form.service_start_date = date(2026, 12, 1)
            form.service_end_date = date(2027, 11, 30)
        self.assertEqual(form.record.cost_center_account_id, cost_center)
        self.assertEqual(form.record.invoice_text_default, "Factura propia {{periodo}}")

    def test_linked_order_allowed_types(self):
        original = self._create_service_order()
        redetermination = self._create_service_order(
            order_type=self.type_redetermination, linked_order_id=original.id
        )
        self.assertIn(self.type_traditional, redetermination.service_allowed_linked_type_ids)
        self.assertNotIn(self.type_redetermination, redetermination.service_allowed_linked_type_ids)
        with self.assertRaises(ValidationError):
            self._create_service_order(
                order_type=self.type_extension, linked_order_id=redetermination.id
            )
        with self.assertRaises(ValidationError):
            self._create_service_order(
                order_type=self.type_redetermination, linked_order_id=redetermination.id
            )
        # A type without restriction accepts any linked order
        self.type_traditional.allowed_linked_type_ids = False
        self.assertIn(
            self.type_redetermination,
            self._create_service_order().service_allowed_linked_type_ids,
        )

    def test_line_product_follows_order_service(self):
        other = self.env["product.product"].create(
            {"name": "Other cleaning service", "type": "service", "sale_ok": True,
             "invoice_policy": "order", "taxes_id": self.service_product.taxes_id.ids}
        )
        order = self._create_service_order()
        prices = order.order_line.mapped("price_unit")
        order.service_product_id = other
        self.assertEqual(order.order_line.product_id, other)
        self.assertEqual(order.order_line.mapped("price_unit"), prices)
        # Lines created with another product take the service of the order
        order2 = self._create_service_order(service_product_id=other.id)
        self.assertEqual(order2.order_line.product_id, other)

    def test_confirm_requires_place_of_service(self):
        order = self._create_service_order()
        order.order_line[0].service_location_id = False
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_confirm_requires_service(self):
        order = self._create_service_order(service_product_id=False)
        with self.assertRaises(UserError):
            order.action_confirm()
        self.assertEqual(order.state, "draft")

    def test_service_order_views_hide_sales_actions(self):
        """The Service orders menu shows only the allowed sales actions; normal sales keep all."""
        def toolbar_xmlids(view_xmlid):
            view = self.env.ref(view_xmlid)
            result = self.env["sale.order"].get_views([[view.id, view.type]], {"toolbar": True})
            ids = [a["id"] for actions in result["views"][view.type]["toolbar"].values() for a in actions]
            return set(
                self.env["ir.model.data"].search(
                    [("model", "=like", "ir.actions.%"), ("res_id", "in", ids)]
                ).mapped("complete_name")
            )

        standard = toolbar_xmlids("sale.view_quotation_tree")
        self.assertIn("sale.action_view_sale_advance_payment_inv", standard)
        service_list = toolbar_xmlids("sale_service_order.view_order_list_service_order")
        self.assertIn("sale.action_mass_cancel_orders", service_list)
        self.assertIn("sale.mail_followers_edit_action_from_sale", service_list)
        for service in (service_list, toolbar_xmlids("sale_service_order.view_order_form_service_order")):
            self.assertNotIn("sale.action_view_sale_advance_payment_inv", service)
            self.assertNotIn("sale.action_report_saleorder", service)
            self.assertNotIn("sale.model_sale_order_action_share", service)

    def test_create_requires_permission(self):
        with self.assertRaises(AccessError):
            self.env["sale.order"].with_user(self.user_plain).create(
                {"is_service_order": True, "partner_id": self.customer.id}
            )
        order = self.env["sale.order"].with_user(self.user_create).create(
            {"is_service_order": True, "partner_id": self.customer.id}
        )
        self.assertTrue(order.is_service_order)
        with self.assertRaises(UserError):
            order.is_service_order = False

    def test_place_of_service_location(self):
        location = self.place.with_company(self.company).property_stock_customer
        self.assertEqual(location.location_id, self.parent_location)
        self.assertEqual(location.usage, "inventory")
        self.assertEqual(location.name, self.place.name)
        self.place.name = "Hospital de Prueba - Anexo"
        self.assertEqual(location.name, "Hospital de Prueba - Anexo")
        self.place.active = False
        self.assertFalse(location.active)
        self.place.active = True
        self.assertTrue(location.active)

    def test_place_of_service_reuses_location(self):
        existing = self.env["stock.location"].create(
            {
                "name": "Hospital de Prueba - Laboratorio",
                "location_id": self.parent_location.id,
                "usage": "inventory",
                "company_id": self.company.id,
            }
        )
        place = self.env["res.partner"].create(
            {
                "name": "Hospital de Prueba - Laboratorio",
                "parent_id": self.customer.id,
                "type": "delivery",
                "is_service_location": True,
            }
        )
        self.assertEqual(place.with_company(self.company).property_stock_customer, existing)

    def test_place_of_service_must_be_delivery_address(self):
        with self.assertRaises(ValidationError):
            self.env["res.partner"].create(
                {"name": "Wrong", "parent_id": self.customer.id, "type": "invoice",
                 "is_service_location": True}
            )

    def test_used_place_of_service_cannot_be_deleted(self):
        self._create_service_order()
        with self.assertRaises(UserError):
            self.place.unlink()
        unused = self.env["res.partner"].create(
            {"name": "Unused place", "parent_id": self.customer.id, "type": "delivery",
             "is_service_location": True}
        )
        unused.unlink()

    def test_item_number_proposed(self):
        order = self._create_service_order()
        order.write({"order_line": [Command.create({
            "service_location_id": self.place.id,
            "product_id": self.service_product.id,
            "price_unit": 100.0,
        })]})
        self.assertEqual(order.order_line[-1].service_item_number, "3")
