====================
Órdenes de servicios
====================

.. |badge1| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3

|badge1|

Manages service contracts awarded by public bodies (or any customer that issues purchase
orders with a validity and a monthly price) from the award to the invoice.

A **service order** is a sales order flagged as a contract, with its own numbering
(``OS/2026/00001``), views and menu (*Sales > Service orders*). Normal sales orders don't
change.

* **Header**: order type, linked order (the order it extends or redetermines, as a service
  order or as a plain number), purchase order (``client_order_ref``, accepts "S/N"),
  procedure, file, administrative act, perfection date, accepted extension and expansion,
  start, end and computed months, billing periodicity, invoice address (the customer entity
  by default), salesperson and contacts to notify, default invoice and delivery texts.
* **Items**: one line per item (*renglón*) of the purchase order, with its place of service,
  months (from the validity), monthly price and total. A place can have several items.
* **Order types** are configurable records with behaviour flags (service deliveries,
  traffic light, linked order required, replaces the linked order, invoiced separately).
  Traditional, Extension and Redetermination come as data.
* **Places of service** are delivery addresses of the customer flagged as such; each gets
  its consumption location (inventory loss) under a configurable parent location, so
  supplies shipped to it are consumed on arrival.
* **Periods**: confirming the order creates one period per item and billing period,
  clipped by the validity. Each period shows its service delivery, conformity, invoices,
  balance and status (pending service delivery, pending conformity, pending invoice, OK,
  invoiced outside the order, closed), and is flagged with problems when it stays pending
  after its month.
* **Service deliveries** (*remitos de servicio*): one per order, place of service and
  period, with every item of that place. Draft, issued, signed, observed and cancelled
  (the number stays registered). The description concatenates the delivery texts of the
  items with the replacement variables resolved.
* **Conformity**: the signed delivery (PDF or image, up to 10 MB), signer and date
  (required by a setting) and observations.
* **Invoicing per period**: one invoice per order and period, one line per item, from the
  order or in batch from *Accounting > Customers > Service periods to invoice*. Customers
  marked *Invoice by place of service* (default of their orders) get one invoice per period
  and place instead, addressed to the place: a delivery address of the customer, so the tax
  data and the receivable stay the customer's.
* **Caps** checked when posting invoices and credit notes: per period (its amount), per
  item (its total) and per order (its total); credit notes free the balance. Invoicing
  below the balance (discount) and invoicing again a period (complement) need special
  permissions. A warning is recorded when a place has no signed conformity, and a setting
  can block it.
* **Expiration traffic light** (green, yellow, red, expired) with configurable thresholds,
  a daily alert job (activity and message on each change), "not renewed" with reason, and
  extensions that take the renewed order out of the light.
* **Analytics**: the project of each order, and the cost center of the customer in the
  business line of the service (found, or created when a setting allows it, proposing a
  similar account instead of duplicating it).
* **Amendments** of invoiced orders (monthly price, new item, cut item, cost center) with reason and
  addendum reference, and an operational **dashboard** of alerts.
* **Permissions**: read only, user and invoicing levels, plus eleven special permissions
  (create orders, amend invoiced orders, change validity, traffic light, outside the order,
  conformity, discounts, delivery books, close from a period, complements, skip the
  conformity block), checked on the server.

Replacement variables of the texts (closed list, resolved in a single pass, never
evaluated as code): ``{{oc}}``, ``{{expediente}}``, ``{{procedimiento}}``, ``{{renglon}}``,
``{{periodo}}``, ``{{servicio}}``, ``{{direccion_servicio}}``, ``{{cliente}}``,
``{{inicio}}``, ``{{fin}}``, ``{{total_os}}``, ``{{total_servicio}}`` and ``{{mensual}}``.

This version of the module is for Odoo 20.0.

**Table of contents**

.. contents::
   :local:

Configuration
=============

#. In *Sales > Configuration > Settings*, block *Service orders*, enable **Service orders**
   for the company and set:

   * **Service locations parent**: the view location under which each place of service
     gets its consumption location (e.g. *Servicios a clientes*), and the **Consumption
     account of the places of service** set on the consumption location of each new place.
   * **Expiration traffic light**: days for yellow (60) and red (30), and the months without
     invoices that raise an alert (2).
   * **Signer and signature date required** (on by default) and **Block invoicing without
     conformity** (off by default).
   * **Cost centers**: the root analytic plan of the cost centers, and **Create cost centers
     automatically** (leave it off until the existing cost centers are linked to their
     customers), and **Cost center required to confirm** (an order can be saved without it,
     but not confirmed).

#. On the service products, set the **Business line** (an analytic sub-plan of the cost
   center plan, e.g. *Limpieza Integral*).
#. Review the order types in *Sales > Configuration > Service orders > Service order types*.
#. Give each user one role in *Sales > Configuration > Service orders > Roles and users*
   (or in the user form, section *Service orders*). Each role includes the ones above it:

   * Read only: sees orders, periods, deliveries and the dashboard.
   * Operator: service deliveries and their conformity.
   * Billing: operator plus invoicing the periods.
   * Contracts: operator plus creating and amending orders, validity, traffic light and
     periods invoiced outside the order. Contracts doesn't invoice.
   * Manager: everything, plus the delivery books, the print calibration and skipping the
     conformity block.

   *Sales > Configuration* is only shown to Sales administrators.

Usage
=====

**Load a contract**

#. *Sales > Service orders > Service orders*, **New**.
#. Pick the customer, the order type and, for extensions and redeterminations, the linked
   order (or type its number). Fill in the purchase order data, the validity and the
   service; the default invoice text comes from the service.
#. Add one line per item of the purchase order: item number, place of service and monthly
   price. Months and totals are computed from the validity.
#. **Confirm**: periods, project and cost center are created.

**Each month**

#. **Generate service deliveries** (from the order or from the menu) for the month: one
   draft per place of service.
#. Review the description, **Issue** (the number is typed, or proposed by the delivery
   book with the Argentinean pre-printed module) and **Print**.
#. When it comes back signed, **Register conformity** with the signed file, signer, date
   and observations.
#. **Invoice periods** from the order, or from *Accounting > Customers > Service periods to
   invoice* in batch. For a discount (e.g. a nonconformity) use the
   *Discount (%)* column with its reason: it settles the period.

**Special cases**

* Periods invoiced or delivered before loading the order: select them in *Periods* and use
  **Outside the order**.
* An extension replaced by the final order: **Close from a period** on the extension.
* Changes of an invoiced order: **Amend** (new monthly price, new item, removed item or cost center; a new cost center applies to the invoices issued from then on).
* A lost renewal: **Traffic light > Mark as not renewed**.

The **Dashboard** lists places without service delivery, deliveries without conformity,
signed periods not invoiced, orders by traffic light color, orders without invoices for
months and invoices with conformity warning; each card opens the records behind it.

Bug Tracker
===========

Bugs are tracked on `GitHub Issues <https://github.com/devzinapsia/sales/issues>`_.

Credits
=======

Authors
-------

* Zinapsia
