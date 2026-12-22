from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from odoo.addons.sale_service_order.tests.common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestPreprintedServiceDelivery(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.book = cls.env["stock.picking.type"].create(
            {
                "name": "Service delivery book (test)",
                "code": "outgoing",
                "sequence_code": "SDBT",
                "warehouse_id": warehouse.id,
                "company_id": cls.company.id,
                "l10n_ar_document_type_id": cls.env.ref("l10n_ar.dc_r_r").id,
                "l10n_ar_voucher_print_mode": "preprinted",
                "l10n_ar_delivery_sequence_prefix": "0001",
                "l10n_ar_next_delivery_number": 31817,
            }
        )
        cls.company.service_delivery_picking_type_id = cls.book
        cls.user_book = new_test_user(
            cls.env, login="so_book",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_book",
            company_id=cls.company.id,
        )
        cls.order = cls._create_service_order(
            delivery_text_default="Limpieza de edificios\n{{periodo}}\n\nOrden de compra N° {{oc}}"
        )
        cls.order.action_confirm()

    def _issued_delivery(self, day=date(2026, 6, 30)):
        delivery = self.order._generate_service_deliveries(day)
        delivery.action_issue()
        return delivery

    def test_number_from_shared_book(self):
        delivery = self._issued_delivery()
        self.assertEqual(delivery.l10n_ar_picking_type_id, self.book)
        self.assertEqual(delivery.name, "0001-00031817")
        self.assertEqual(self.book.l10n_ar_next_delivery_number, 31818)
        second = self._issued_delivery(date(2026, 7, 31))
        self.assertEqual(second.name, "0001-00031818")

    def test_one_number_per_sheet(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.description = "\n".join("Line %s" % i for i in range(20))
        self.assertEqual(len(delivery._get_preprinted_pages()), 2)
        delivery.action_issue()
        self.assertEqual(delivery.name, "0001-00031817, 0001-00031818")
        self.assertEqual(self.book.l10n_ar_next_delivery_number, 31819)

    def test_print_and_reprint_keep_number(self):
        # Without a document layout, Odoo asks an administrator to choose it before printing
        self.company.external_report_layout_id = self.env.ref("web.external_layout_standard")
        delivery = self._issued_delivery()
        action = delivery.action_print()
        self.assertEqual(
            action["report_name"],
            "l10n_ar_sale_service_order_preprinted.report_service_delivery_preprinted_a4",
        )
        self.assertTrue(delivery.printed)
        delivery.action_print()
        self.assertEqual(delivery.name, "0001-00031817")
        html = self.env["ir.actions.report"]._render_qweb_html(
            "l10n_ar_sale_service_order_preprinted.action_report_service_delivery_preprinted_a4",
            delivery.ids,
        )[0].decode()
        self.assertIn(self.customer.name, html)
        self.assertIn("Limpieza de edificios", html)
        self.assertIn("100-0001-OC24", html)
        self.assertNotIn("0001-00031817", html)  # the number is on the paper
        self.assertNotIn("CAI", html)

    def test_calibration_offsets(self):
        delivery = self._issued_delivery()
        with self.assertRaises(AccessError):
            self.book.with_user(self.user_plain).service_print_margin_top_mm = 2.0
        self.book.with_user(self.user_book).write(
            {"service_print_margin_top_mm": 2.0, "service_print_margin_left_mm": -1.5}
        )
        html = self.env["ir.actions.report"]._render_qweb_html(
            "l10n_ar_sale_service_order_preprinted.action_report_service_delivery_preprinted_a4",
            delivery.ids,
        )[0].decode()
        self.assertIn("top: 80.0mm; left: 34.5mm", html)  # customer name moved by the offsets

    def test_number_correction_after_print_needs_permission(self):
        delivery = self._issued_delivery()
        delivery.action_print()
        with self.assertRaises(AccessError):
            delivery.with_user(self.user_plain).name = "0001-00031900"
        delivery.with_user(self.user_book).name = "0001-00031900"
        self.assertEqual(delivery.name, "0001-00031900")

    def test_vat_box(self):
        Delivery = self.env["sale.service.delivery"]
        ri = self.env.ref("l10n_ar.res_IVARI")
        exempt = self.env.ref("l10n_ar.res_IVAE")
        final = self.env.ref("l10n_ar.res_CF")
        self.customer.l10n_ar_afip_responsibility_type_id = ri
        self.assertEqual(Delivery._preprinted_iva_box(self.customer), "ri")
        self.customer.l10n_ar_afip_responsibility_type_id = exempt
        self.assertEqual(Delivery._preprinted_iva_box(self.place), "exempt")
        self.customer.l10n_ar_afip_responsibility_type_id = final
        self.assertEqual(Delivery._preprinted_iva_box(self.customer), "not_responsible")
