Glue between ``sale_service_order`` and the Argentinean localization: the invoices created
from the periods of a service order carry the ARCA service dates
(``l10n_ar_afip_service_start`` / ``l10n_ar_afip_service_end``) of the period, clipped by the
validity of the order in its first and last months.

It installs automatically when both modules are installed.

This version of the module is for Odoo 20.0.
