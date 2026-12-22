Prints the service deliveries of ``sale_service_order`` on the pre-printed delivery forms
(*remito código 91*) of Argentinean printers, reusing Adhoc's ``l10n_ar_stock_preprinted``.

* **Delivery book**: the operation type that already numbers the supplies deliveries
  (``l10n_ar_stock`` document type, point of sale prefix and sequence, and
  ``l10n_ar_stock_preprinted`` print mode). Service deliveries use the same book, so both
  kinds consume the numbers of the same paper. No new numbering model is created.
* **Numbering**: when issuing, the delivery takes the next number of the book, one per
  printed sheet (12 description lines per sheet on the default form), comma separated,
  like the pre-printed supplies deliveries. The number can be corrected before printing;
  after printing only with the delivery books permission. CAI, its expiration and range
  are not checked nor printed: they come on the paper.
* **Print format**: a classic QWeb report with its paper format, chosen per book in
  *Service delivery print format*. The default one is the A4 form measured on the real
  paper (date, company name, address, city, CUIT, VAT condition box, quantity and
  description), with absolute positions in millimetres. A new form is a new report
  maintained by the developers.
* **Calibration**: top and left offsets (mm) per book, to adjust each printer.
* Reprinting keeps the number; cancelling keeps it registered.

This version of the module is for Odoo 20.0.
