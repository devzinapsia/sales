from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from .common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceInvoicing(ServiceOrderCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_invoice = new_test_user(
            cls.env, login="so_invoice",
            groups="sale_service_order.group_service_order_invoice,account.group_account_invoice",
            company_id=cls.company.id,
        )
        # The Billing role brings discounts and complements; an accountant posting
        # invoices without the role has neither
        cls.user_discount = cls.user_complement = cls.user_invoice
        cls.user_accountant = new_test_user(
            cls.env, login="so_accountant",
            groups="sale_service_order.group_service_order_user,account.group_account_invoice",
            company_id=cls.company.id,
        )
        cls.order = cls._create_service_order()
        cls.order.action_confirm()

    def _periods(self, month=date(2024, 12, 1)):
        return self.order.service_period_ids.filtered(lambda p: p.date_from == month)

    def _invoice(self, periods, user, amounts=None):
        action = periods.with_user(user).action_invoice()
        wizard = self.env[action["res_model"]].with_user(user).with_context(action["context"]).create({})
        for line in wizard.line_ids:
            if amounts and line.period_id in amounts:
                line.amount = amounts[line.period_id]
        result = wizard.action_create_invoices()
        if result.get("res_id"):
            return self.env["account.move"].browse(result["res_id"])
        return self.env["account.move"].search(result["domain"])

    def test_invoice_wizard_from_form(self):
        """Saving the wizard through its form view keeps the period of each line."""
        periods = self._periods()
        action = periods.with_user(self.user_invoice).action_invoice()
        wizard_form = Form(self.env[action["res_model"]].with_user(self.user_invoice).with_context(action["context"]))
        wizard = wizard_form.save()
        self.assertEqual(wizard.line_ids.period_id, periods)
        result = wizard.action_create_invoices()
        invoices = self.env["account.move"].browse(result["res_id"]) if result.get("res_id") else \
            self.env["account.move"].search(result["domain"])
        self.assertTrue(invoices)

    def test_invoice_full_period(self):
        periods = self._periods()
        invoice = self._invoice(periods, self.user_invoice)
        self.assertEqual(len(invoice), 1)
        self.assertEqual(invoice.service_order_id, self.order)
        self.assertEqual(invoice.partner_id, self.customer)
        self.assertEqual(invoice.ref, "100-0001-OC24")
        self.assertEqual(len(invoice.invoice_line_ids), 2)
        self.assertAlmostEqual(invoice.amount_total, 61826341.50 + 18547902.45, places=2)
        self.assertEqual(invoice.invoice_line_ids.service_period_id, periods)
        # No service deliveries: the warning is recorded, invoicing goes on
        self.assertIn(self.place.name, invoice.service_conformity_warning)
        self.assertIn(self.place.name, self.order.message_ids[0].body)
        invoice.with_user(self.user_invoice).action_post()
        self.assertEqual(set(periods.mapped("state")), {"ok"})
        self.assertEqual(sum(periods.mapped("balance")), 0.0)
        self.assertEqual(self.order.order_line[0].qty_invoiced, 1.0)

    def test_period_cap_blocks_posting(self):
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_invoice)
        invoice.invoice_line_ids.price_unit += 100.0
        with self.assertRaises(ValidationError):
            invoice.with_user(self.user_invoice).action_post()

    def test_credit_note_frees_balance(self):
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_invoice)
        invoice.with_user(self.user_invoice).action_post()
        self.assertEqual(period.state, "ok")
        reversal = invoice._reverse_moves()
        self.assertEqual(reversal.invoice_line_ids.service_period_id, period)
        reversal.action_post()
        self.assertAlmostEqual(period.balance, period.amount_cap, places=2)
        # Invoiced again in full: not a complement, the credit note freed the balance
        again = self._invoice(period, self.user_invoice)
        again.with_user(self.user_invoice).action_post()
        self.assertEqual(period.state, "ok")

    def test_credit_note_cannot_exceed_invoiced(self):
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_discount, amounts={period: 1000.0})
        invoice.with_user(self.user_discount).action_post()
        reversal = invoice._reverse_moves()
        reversal.invoice_line_ids.price_unit = 5000.0
        with self.assertRaises(ValidationError):
            reversal.action_post()

    def test_discount_needs_permission(self):
        period = self._periods()[0]
        discounted = self._invoice(period, self.user_discount, amounts={period: 1000.0})
        self.assertTrue(
            any(self.user_discount.name in body for body in self.order.message_ids.mapped("body"))
        )
        discounted.button_cancel()
        # Lowering the amount by hand on the draft is also controlled when posting
        invoice = self._invoice(period, self.user_invoice)
        invoice.invoice_line_ids.price_unit = 1000.0
        with self.assertRaises(AccessError):
            invoice.with_user(self.user_accountant).action_post()
        invoice.with_user(self.user_discount).action_post()
        self.assertEqual(period.state, "pending_delivery")
        self.assertAlmostEqual(period.balance, period.amount_cap - 1000.0, places=2)

    def test_discount_percent_settles_period(self):
        """A discount % settles the period: the line shows the full price and the
        discount, and the period is invoiced with no balance left."""
        period = self._periods()[0]
        action = period.with_user(self.user_discount).action_invoice()
        wizard = self.env[action["res_model"]].with_user(self.user_discount).with_context(action["context"]).create({})
        line = wizard.line_ids
        line.discount_percent = 10.0
        line.discount_reason = False
        with self.assertRaises(UserError):
            wizard.action_create_invoices()
        line.discount_reason = "Disconformidad remito 0001-00000001"
        self.assertAlmostEqual(line.net_amount, period.balance * 0.9, places=2)
        cap = period.amount_cap
        result = wizard.action_create_invoices()
        invoice = self.env["account.move"].browse(result["res_id"])
        inv_line = invoice.invoice_line_ids.filtered(lambda l: l.service_period_id == period)
        self.assertEqual(inv_line.discount, 10.0)
        self.assertEqual(inv_line.service_discount_reason, "Disconformidad remito 0001-00000001")
        self.assertIn("Disconformidad remito 0001-00000001", inv_line.name)
        self.assertAlmostEqual(inv_line.price_total, cap * 0.9, places=1)
        # Posting needs the discount permission
        with self.assertRaises(AccessError):
            invoice.with_user(self.user_accountant).action_post()
        invoice.with_user(self.user_discount).action_post()
        self.assertAlmostEqual(period.balance, 0.0, places=1)
        self.assertAlmostEqual(period.discount_amount, cap * 0.1, places=1)
        self.assertEqual(period.discount_reason, "Disconformidad remito 0001-00000001")
        self.assertIn(period.state, ("ok", "pending_delivery"))
        self.assertNotEqual(period.state, "pending_invoice")
        # A credit note of the invoice frees the period again
        reversal = invoice._reverse_moves()
        reversal.action_post()
        self.assertAlmostEqual(period.balance, cap, places=1)
        self.assertAlmostEqual(period.discount_amount, 0.0, places=1)

    def test_discount_typed_on_draft_invoice(self):
        """A discount typed by hand on the draft invoice needs its reason, is printed in
        the line and settles the period too."""
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_discount)
        line = invoice.invoice_line_ids.filtered(lambda l: l.service_period_id == period)
        line.discount = 10.0
        with self.assertRaises(UserError):
            invoice.with_user(self.user_discount).action_post()
        line.service_discount_reason = "Faltó personal"
        invoice.with_user(self.user_discount).action_post()
        self.assertIn("Faltó personal", line.name)
        self.assertAlmostEqual(period.balance, 0.0, places=1)

    def test_complement_needs_permission(self):
        period = self._periods()[0]
        first = self._invoice(period, self.user_discount, amounts={period: 1000.0})
        first.with_user(self.user_discount).action_post()
        second = self._invoice(period, self.user_complement)
        with self.assertRaises(AccessError):
            second.with_user(self.user_accountant).action_post()
        second.with_user(self.user_complement).action_post()
        self.assertAlmostEqual(period.balance, 0.0, places=2)

    def test_item_total_cap(self):
        line = self.order.order_line[0]
        periods = line.service_period_ids.sorted("date_from")
        # Every other period invoiced outside the order, and one period amended up
        for period in periods[1:]:
            period.sudo().outside_amount = period.amount_cap
        first = periods[0]
        first.sudo().amount_cap = first.amount_cap + 500.0
        invoice = self._invoice(first, self.user_invoice)
        with self.assertRaises(ValidationError):
            invoice.with_user(self.user_invoice).action_post()

    def test_standard_invoicing_is_blocked(self):
        with self.assertRaises(UserError):
            self.order._create_invoices()

    def test_block_without_conformity(self):
        self.company.service_block_invoice_without_signature = True
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_invoice)
        with self.assertRaises(UserError):
            invoice.with_user(self.user_invoice).action_post()
        skipper = new_test_user(
            self.env, login="so_skip",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_skip_conformity,account.group_account_invoice",
            company_id=self.company.id,
        )
        invoice.with_user(skipper).action_post()
        self.assertEqual(invoice.state, "posted")
        self.assertIn(skipper.name, invoice.message_ids[0].body)
        self.assertIn(self.place.name, self.order.message_ids[0].body)

    def test_hint_on_invoice_without_order(self):
        with Form(self.env["account.move"].with_context(default_move_type="out_invoice")) as move_form:
            move_form.partner_id = self.customer
            move_form.journal_id = self.sale_journal
            with move_form.invoice_line_ids.new() as line:
                line.product_id = self.service_product
                line.price_unit = 10.0
        move = move_form.save()
        # The order still has periods to invoice: an informative notice, not a block
        self.assertIn(self.order.name, move.service_order_hint)
        self.order.service_period_ids.sudo().write({"closed": True})
        move.invalidate_recordset(["service_order_hint"])
        self.assertFalse(move.service_order_hint)

    def test_credit_note_restores_balance(self):
        period = self._periods()[0]
        invoice = self._invoice(period, self.user_invoice)
        invoice.with_user(self.user_invoice).action_post()
        self.assertAlmostEqual(period.balance, 0.0, places=2)
        # Full credit note: the period is pending invoice again
        reversal = invoice._reverse_moves()
        reversal.action_post()
        self.assertAlmostEqual(period.balance, period.amount_cap, places=2)
        self.assertNotEqual(period.state, "ok")
        # Invoice again, then a partial credit note gives back only its amount
        again = self._invoice(period, self.user_invoice)
        again.with_user(self.user_invoice).action_post()
        partial = again._reverse_moves()
        partial.invoice_line_ids.price_unit = partial.invoice_line_ids.price_unit / 2
        partial.action_post()
        self.assertAlmostEqual(
            period.balance, partial.invoice_line_ids.price_total, places=2
        )

    def test_invoice_outside_order_is_recorded(self):
        """A hand-made invoice for a customer with periods to invoice leaves a note in the
        chatter and can be found with its filter and dashboard card."""
        move = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.customer.id,
                "journal_id": self.sale_journal.id,
                "invoice_line_ids": [(0, 0, {"product_id": self.service_product.id, "price_unit": 10.0})],
            }
        )
        move.action_post()
        self.assertIn(self.order.name, move.service_outside_order_warning)
        self.assertIn(self.order.name, move.message_ids[0].body)
        self.assertIn(
            move,
            self.env["account.move"].search([("service_outside_order_warning", "!=", False)]),
        )
        alerts = self.env["sale.service.order.alert"].search(
            [("company_id", "=", self.company.id), ("alert", "=", "outside_order")]
        )
        self.assertGreaterEqual(alerts.record_count, 1)
        # Invoices from the order are not flagged
        invoice = self._invoice(self._periods(), self.user_invoice)
        invoice.with_user(self.user_invoice).action_post()
        self.assertFalse(invoice.service_outside_order_warning)

    def test_texts_editable_after_invoicing(self):
        """The purchase order number and the texts of an invoiced order can be corrected;
        the chatter keeps the previous values. Amounts stay locked."""
        invoice = self._invoice(self._periods(), self.user_invoice)
        invoice.with_user(self.user_invoice).action_post()
        # Start the tracking from a clean transaction state (the invoicing above also wrote
        # the order)
        self.env.cr.precommit.run()
        order = self.order.with_user(self.user_create)
        line = order.order_line[0]
        order.write(
            {
                "client_order_ref": "100-0002-OC24",
                "order_line": [(1, line.id, {"invoice_text": "Nuevo texto {{periodo}}"})],
            }
        )
        self.assertEqual(line.invoice_text, "Nuevo texto {{periodo}}")
        # Tracking values are written when the transaction is about to commit
        self.env.cr.precommit.run()
        bodies = " ".join(self.order.message_ids.mapped("body"))
        self.assertIn("Nuevo texto", bodies)
        tracked = self.env["mail.tracking.value"].sudo().search(
            [
                ("mail_message_id.model", "=", "sale.order"),
                ("mail_message_id.res_id", "=", self.order.id),
                ("field_id.name", "=", "client_order_ref"),
            ]
        )
        self.assertEqual(tracked[:1].new_value_char, "100-0002-OC24")
        with self.assertRaises(AccessError):
            order.write({"order_line": [(1, line.id, {"price_unit": 1.0})]})

    def test_invoice_by_place_of_service(self):
        """Invoiced by place: one invoice per place, addressed to it; the receivable and the
        tax data stay the customer's. Consolidated orders keep one invoice for every place."""
        second_place = self.place.copy({"name": "Hospital de Prueba - Anexo"})
        self.customer.service_invoice_by_location = True
        order = self._create_service_order()
        self.assertTrue(order.service_invoice_by_location)
        order.order_line[1].service_location_id = second_place
        order.action_confirm()
        periods = order.service_period_ids.filtered(lambda p: p.date_from == date(2024, 12, 1))
        invoices = self._invoice(periods, self.user_invoice)
        self.assertEqual(len(invoices), 2)
        self.assertEqual(invoices.partner_id, self.place | second_place)
        self.assertEqual(invoices.commercial_partner_id, self.customer)
        for invoice in invoices:
            self.assertEqual(invoice.invoice_line_ids.service_period_id.service_location_id, invoice.partner_id)
        # Locked once invoiced
        with self.assertRaises(AccessError):
            order.with_user(self.user_invoice).service_invoice_by_location = False
        # The order of the class was created before: consolidated
        self.assertFalse(self.order.service_invoice_by_location)

    def test_order_journal_wins_over_settings(self):
        """The invoicing journal of the order wins over the one of the settings."""
        journal_settings = self.sale_journal.copy({"name": "OS settings", "code": "OSS"})
        self.company.service_invoice_journal_id = journal_settings
        self.order.journal_id = False
        invoice = self._invoice(self._periods(), self.user_invoice)
        self.assertEqual(invoice.journal_id, journal_settings)
        self.order.journal_id = self.sale_journal
        invoice = self._invoice(self._periods(date(2025, 1, 1)), self.user_invoice)
        self.assertEqual(invoice.journal_id, self.sale_journal)
