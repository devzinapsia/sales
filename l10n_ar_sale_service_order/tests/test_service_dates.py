from datetime import date

from odoo.tests import tagged

from odoo.addons.sale_service_order.tests.common import ServiceOrderCommon


@tagged("post_install", "-at_install")
class TestServiceDates(ServiceOrderCommon):
    def test_invoice_service_dates_are_the_period(self):
        order = self._create_service_order(start="2024-12-15", end="2026-11-30")
        order.action_confirm()
        first = order.service_period_ids.filtered(lambda p: p.date_from == date(2024, 12, 15))
        invoice = order._create_service_invoices({period: period.amount_cap for period in first})
        self.assertEqual(invoice.l10n_ar_afip_service_start, date(2024, 12, 15))
        self.assertEqual(invoice.l10n_ar_afip_service_end, date(2024, 12, 31))
