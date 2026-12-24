===========================================
Remitos de servicio preimpresos (Argentina)
===========================================

.. |badge1| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3

|badge1|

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

**Table of contents**

.. contents::
   :local:

Configuration
=============

#. In *Inventory > Configuration > Operation types*, open the operation type that holds the
   pre-printed delivery book (e.g. point of sale 0001): document type *Remito*, *Delivery
   print mode* set to *Pre-printed*, prefix and next number matching the next form of the
   paper book.
#. With the delivery books permission, set its **Service delivery print format** (the A4
   form by default) and the **Top offset** / **Left offset** after printing a test on a
   real form.
#. In *Sales > Configuration > Settings*, block *Service orders*, set the **Service
   deliveries book**.

Usage
=====

#. Generate and review the service delivery as usual.
#. Type the number of the first sheet you will print on, checking it against the
   pre-printed book (``150`` is enough: the point of sale and the zeros are completed). When
   the delivery takes several sheets, the next numbers follow it (150, 151...) and a warning
   asks to check you have all of them. Leave it empty and **Issue** takes the next free
   numbers of the delivery book.
#. **Print** on the pre-printed form. It can be printed again without changing the number.
#. If a form is torn or wasted, **Cancel** the delivery: its number stays registered.

The pre-printed book is shared by service deliveries and supplies transfers, and its sheets
are handed out among employees:

* The delivery guide number of transfers can also be typed by hand; when empty,
  **Generate delivery guide** takes the next free numbers of the book.
* A number can't be used twice in the book, on a transfer or a service delivery (cancelled
  ones included: their sheet was used).
* The numbers proposed by the book skip the ones already typed by hand.
* A delivery takes as many numbers as printed sheets. The service delivery shows its
  **Sheets to print**. Typing only the first number completes the next sheets, with a
  warning when there are several; numbers typed one by one (comma separated, e.g. not
  consecutive) must be as many as the sheets.

Bug Tracker
===========

Bugs are tracked on `GitHub Issues <https://github.com/devzinapsia/sales/issues>`_.

Credits
=======

Authors
-------

* Zinapsia
