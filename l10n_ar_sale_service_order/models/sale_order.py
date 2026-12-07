from odoo import models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _prepare_service_invoice_values(self, date_from, date_to):
        """ARCA service dates of the invoice: the period, clipped by the validity in the
        first and last months (periods are already clipped)."""
        vals = super()._prepare_service_invoice_values(date_from, date_to)
        vals.update(
            {
                "l10n_ar_afip_service_start": date_from,
                "l10n_ar_afip_service_end": date_to,
            }
        )
        return vals
