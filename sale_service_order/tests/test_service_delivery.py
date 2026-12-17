import base64
from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.sale_service_order.models.service_text import render_service_text

from .common import ServiceOrderCommon

PDF_CONTENT = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF"


@tagged("post_install", "-at_install")
class TestServiceDelivery(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_conformity = new_test_user(
            cls.env,
            login="so_conformity",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_conformity",
            company_id=cls.company.id,
        )
        cls.order = cls._create_service_order(
            delivery_text_default=(
                "Servicio de limpieza\n- {{servicio}}, {{direccion_servicio}}\n"
                "N° de Orden de Compra: {{oc}}\nPeríodo: {{periodo}}"
            )
        )
        cls.order.action_confirm()

    def _generate(self, day=date(2026, 6, 30)):
        return self.order._generate_service_deliveries(day)

    def _sign(self, delivery, user=None, content=PDF_CONTENT, **vals):
        values = {
            "delivery_id": delivery.id,
            "signed_by": "Jane Doe",
            "signed_date": date(2026, 7, 2),
            "attachment": base64.b64encode(content),
            "attachment_name": "signed.pdf",
        }
        values.update(vals)
        wizard = self.env["sale.service.delivery.sign.wizard"].with_user(
            user or self.user_conformity
        ).create(values)
        wizard.action_confirm()

    # --- replacement variables --------------------------------------------------------

    def test_render_closed_list(self):
        values = {"oc": "103-4033-OC24", "cliente": "Hospital"}
        self.assertEqual(render_service_text("OC {{oc}} - {{ cliente }}", values), "OC 103-4033-OC24 - Hospital")
        # Unknown variables stay as typed
        self.assertEqual(render_service_text("{{unknown}} {{oc}}", values), "{{unknown}} 103-4033-OC24")
        self.assertEqual(render_service_text("{{ object.sudo() }}", values), "{{ object.sudo() }}")

    def test_render_injection_attempts(self):
        values = {"oc": "{{cliente}}", "cliente": "<script>alert(1)</script>"}
        # One pass: a value that looks like a variable isn't expanded again
        self.assertEqual(render_service_text("{{oc}}", values), "{{cliente}}")
        # Nested braces: only the inner, valid variable is replaced
        self.assertEqual(render_service_text("{{ {{oc}} }}", values), "{{ {{cliente}} }}")
        # HTML is kept as plain text: it is escaped where it's rendered
        self.assertEqual(
            render_service_text("<b>{{cliente}}</b>", values), "<b><script>alert(1)</script></b>"
        )
        delivery = self._generate()
        delivery.description = "<script>alert(1)</script>"
        html = self.env["ir.actions.report"]._render_qweb_html(
            "sale_service_order.action_report_service_delivery", delivery.ids
        )[0].decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    # --- generation -------------------------------------------------------------------

    def test_generate_one_per_place_and_month(self):
        delivery = self._generate()
        self.assertEqual(len(delivery), 1)  # two items, same place
        self.assertEqual(delivery.order_line_ids, self.order.order_line)
        self.assertEqual(delivery.period_start, date(2026, 6, 1))
        self.assertEqual(delivery.period_end, date(2026, 6, 30))
        self.assertEqual(delivery.description.count("Servicio de limpieza"), 1)  # same text once
        self.assertIn("100-0001-OC24", delivery.description)
        self.assertIn("01/06/2026", delivery.description)
        self.assertIn("Calle 1 N° 100, La Plata", delivery.description)
        self.assertEqual(len(delivery.period_ids), 2)
        self.assertFalse(self._generate())  # idempotent

    def test_default_date_and_period(self):
        delivery = self.env["sale.service.delivery"].create(
            {"order_id": self.order.id, "service_location_id": self.place.id, "date": date(2024, 12, 15)}
        )
        self.assertEqual((delivery.period_start, delivery.period_end), (date(2024, 12, 1), date(2024, 12, 31)))

    def test_redetermination_has_no_deliveries(self):
        redetermination = self._create_service_order(
            order_type=self.type_redetermination, linked_order_id=self.order.id
        )
        redetermination.action_confirm()
        self.assertFalse(redetermination._generate_service_deliveries(date(2026, 6, 30)))
        with self.assertRaises(ValidationError):
            self.env["sale.service.delivery"].create(
                {"order_id": redetermination.id, "service_location_id": self.place.id}
            )

    # --- workflow ---------------------------------------------------------------------

    def test_issue_sign_and_period_states(self):
        delivery = self._generate()
        period = delivery.period_ids[0]
        self.assertEqual(period.state, "pending_delivery")
        with self.assertRaises(UserError):
            delivery.action_issue()  # no number and no delivery book
        delivery.name = "0001-00031817"
        delivery.action_issue()
        self.assertEqual(delivery.state, "issued")
        self.assertEqual(period.state, "pending_signature")
        self._sign(delivery)
        self.assertEqual(delivery.state, "signed")
        self.assertEqual(period.state, "pending_invoice")
        attachment = delivery.signature_attachment_id
        self.assertEqual((attachment.res_model, attachment.res_id), (delivery._name, delivery.id))
        self.assertEqual(attachment.mimetype, "application/pdf")
        self.assertEqual(delivery.conformity_user_id, self.user_conformity)

    def test_observed_delivery(self):
        delivery = self._generate()
        delivery.name = "0001-00031818"
        delivery.action_issue()
        self._sign(delivery, observations="Floor 3 wasn't cleaned on the 14th")
        self.assertEqual(delivery.state, "observed")
        self.assertEqual(delivery.period_ids[0].state, "pending_invoice")

    def test_conformity_permission_and_file_checks(self):
        delivery = self._generate()
        delivery.name = "0001-00031819"
        delivery.action_issue()
        reader = new_test_user(
            self.env, login="so_reader_conformity",
            groups="sale_service_order.group_service_order_readonly",
            company_id=self.company.id,
        )
        with self.assertRaises(AccessError):
            self._sign(delivery, user=reader)
        with self.assertRaises(AccessError):
            delivery.with_user(reader).action_register_conformity()
        with self.assertRaises(UserError):
            self._sign(delivery, content=b"plain text, not a signed delivery")
        with self.assertRaises(UserError):
            self._sign(delivery, signed_by=False)
        # Status can't be forced through write by RPC
        with self.assertRaises(AccessError):
            delivery.with_user(self.user_conformity).write({"state": "signed"})
        self.assertEqual(delivery.state, "issued")

    def test_generate_from_order_keeps_that_order(self):
        """Opened from an order, the wizard proposes only that order, in its last month
        when it already ended."""
        other = self._create_service_order(start="2026-01-01", end="2027-12-31", client_order_ref="200-0002-OC26")
        other.action_confirm()
        action = self.order.action_generate_service_deliveries()
        wizard = Form(self.env[action["res_model"]].with_context(action["context"])).save()
        self.assertEqual(wizard.order_ids, self.order)
        self.assertLessEqual(wizard.date, self.order.service_end_date)
        wizard.action_generate()
        self.assertTrue(self.order.service_delivery_count)
        self.assertFalse(other.service_delivery_count)

    def test_manual_creation_from_form(self):
        """The form sends the draft state and empty conformity fields: creating works,
        a real workflow value is still refused."""
        Delivery = self.env["sale.service.delivery"].with_user(self.user_conformity)
        vals = {
            "order_id": self.order.id, "service_location_id": self.place.id,
            "date": date(2024, 12, 15), "state": "draft", "signed_by": False, "observations": False,
        }
        delivery = Delivery.create(dict(vals))
        self.assertEqual(delivery.state, "draft")
        delivery.unlink()
        with self.assertRaises(AccessError):
            Delivery.create(dict(vals, state="signed"))

    def test_cancel_keeps_number_and_allows_new_delivery(self):
        delivery = self._generate()
        delivery.name = "0001-00031820"
        delivery.action_issue()
        with self.assertRaises(UserError):
            delivery.unlink()
        wizard = self.env["sale.service.delivery.cancel.wizard"].create(
            {"delivery_id": delivery.id, "reason": "Form torn while printing"}
        )
        wizard.action_confirm()
        self.assertEqual((delivery.state, delivery.name), ("cancel", "0001-00031820"))
        self.assertIn("Form torn while printing", delivery.message_ids[0].body)
        new = self._generate()
        self.assertEqual(len(new), 1)

    def test_unique_order_place_period(self):
        self._generate()
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            with self.env.cr.savepoint():
                self.env["sale.service.delivery"].create(
                    {"order_id": self.order.id, "service_location_id": self.place.id,
                     "date": date(2026, 6, 15)}
                )

    def test_print(self):
        # A company without document layout would get the layout configurator instead
        if not self.company.external_report_layout_id:
            self.company.external_report_layout_id = self.env.ref("web.external_layout_standard")
        delivery = self._generate()
        delivery.name = "0001-00031821"
        delivery.action_issue()
        action = delivery.action_print()
        self.assertEqual(action["report_name"], "sale_service_order.report_service_delivery")
        self.assertTrue(delivery.printed)
