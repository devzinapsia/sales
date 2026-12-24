from datetime import date
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.l10n_ar_stock_preprinted.models.stock_picking import (
    StockPicking as PreprintedPicking,
)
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

    def setUp(self):
        super().setUp()
        # Counting the sheets of a transfer renders its PDF, not available in tests
        patcher = patch.object(PreprintedPicking, "_l10n_ar_count_preprinted_sheets", return_value=1)
        self.count_sheets = patcher.start()
        self.addCleanup(patcher.stop)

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

    # === Number typed by hand on the shared book === #

    def _picking(self, number=False):
        return self.env["stock.picking"].create(
            {
                "picking_type_id": self.book.id,
                "partner_id": self.customer.id,
                "location_id": self.book.default_location_src_id.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
                "l10n_ar_delivery_guide_number": number,
            }
        )

    def test_typed_number_is_used_and_completed(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.name = "150"
        self.assertEqual(delivery.name, "0001-00000150")
        delivery.action_issue()
        self.assertEqual(delivery.name, "0001-00000150")
        # the book wasn't consumed
        self.assertEqual(self.book.l10n_ar_next_delivery_number, 31817)

    def test_typed_number_of_another_point_of_sale(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        with self.assertRaises(UserError):
            delivery.name = "0002-00000150"
        with self.assertRaises(UserError):
            delivery.name = "0001-ABC"

    def test_number_used_by_a_transfer_is_refused(self):
        self._picking("1-31900")
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        with self.assertRaises(ValidationError):
            delivery.name = "0001-00031900"

    def test_number_used_by_a_service_delivery_is_refused_on_transfers(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.name = "0001-00031900"
        picking = self._picking()
        with self.assertRaises(ValidationError):
            picking.l10n_ar_delivery_guide_number = "31900"
        with self.assertRaises(ValidationError):
            picking.l10n_ar_delivery_guide_number = "0001-00031901,0001-00031901"
        picking.l10n_ar_delivery_guide_number = "31901"
        self.assertEqual(picking.l10n_ar_delivery_guide_number, "0001-00031901")
        self.assertTrue(picking.l10n_ar_cai_data)

    def test_cancelled_delivery_keeps_its_number_used(self):
        delivery = self._issued_delivery()
        delivery._cancel("Torn form")
        second = self.order._generate_service_deliveries(date(2026, 6, 30))
        with self.assertRaises(ValidationError):
            second.name = delivery.name

    def test_proposal_skips_numbers_typed_by_hand(self):
        self._picking("0001-00031817")
        self._picking("0001-00031818")
        delivery = self._issued_delivery()
        self.assertEqual(delivery.name, "0001-00031819")

    def test_transfer_guide_skips_used_numbers_and_keeps_typed_one(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.name = "31817"
        picking = self._picking()
        picking.l10n_ar_action_create_delivery_guide()
        self.assertEqual(picking.l10n_ar_delivery_guide_number, "0001-00031818")
        typed = self._picking("31950")
        typed.l10n_ar_action_create_delivery_guide()
        self.assertEqual(typed.l10n_ar_delivery_guide_number, "0001-00031950")
        self.env.invalidate_all()
        self.assertEqual(self.book.l10n_ar_next_delivery_number, 31819)

    def test_first_number_completes_the_next_sheets(self):
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.description = "\n".join("Line %s" % i for i in range(20))
        self.assertEqual(delivery.l10n_ar_sheet_count, 2)
        delivery.name = "150"
        self.assertEqual(delivery.name, "0001-00000150, 0001-00000151")
        # the form warns to check the sheets
        warning = delivery._onchange_l10n_ar_delivery_numbers()["warning"]
        self.assertIn("0001-00000151", warning["message"])
        # a longer text takes one more sheet, before printing
        delivery.description = "\n".join("Line %s" % i for i in range(30))
        self.assertEqual(delivery.name, "0001-00000150, 0001-00000151, 0001-00000152")
        delivery.action_issue()
        self.assertEqual(self.book.l10n_ar_next_delivery_number, 31817)
        # numbers typed one by one must match the sheets
        with self.assertRaises(ValidationError):
            delivery.name = "160, 170"
        delivery.name = "160, 170, 180"
        self.assertEqual(delivery.name, "0001-00000160, 0001-00000170, 0001-00000180")

    def test_completed_sheet_already_used(self):
        self._picking("0001-00000151")
        delivery = self.order._generate_service_deliveries(date(2026, 6, 30))
        delivery.description = "\n".join("Line %s" % i for i in range(20))
        with self.assertRaises(ValidationError):
            delivery.name = "150"

    def test_first_number_of_a_transfer_completes_the_next_sheets(self):
        picking = self._picking()
        self.count_sheets.return_value = 2
        picking.l10n_ar_delivery_guide_number = "32000"
        self.assertEqual(picking.l10n_ar_delivery_guide_number, "0001-00032000,0001-00032001")
        with self.assertRaises(ValidationError):
            picking.l10n_ar_delivery_guide_number = "33000,33001,33002"
        picking.l10n_ar_delivery_guide_number = "33000,33005"
        self.assertEqual(picking.l10n_ar_delivery_guide_number, "0001-00033000,0001-00033005")
        # numbered by the book: as many numbers as sheets
        other = self._picking()
        other.l10n_ar_action_create_delivery_guide()
        self.assertEqual(other.l10n_ar_delivery_guide_number, "0001-00031817,0001-00031818")
