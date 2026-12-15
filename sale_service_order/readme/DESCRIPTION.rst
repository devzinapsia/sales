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
* **Amendments** of invoiced orders (monthly price, new item, cut item) with reason and
  addendum reference, and an operational **dashboard** of alerts.
* **Permissions**: read only, user and invoicing levels, plus eleven special permissions
  (create orders, amend invoiced orders, change validity, traffic light, outside the order,
  conformity, discounts, delivery books, close from a period, complements, skip the
  conformity block), checked on the server.

Replacement variables of the texts (closed list, resolved in a single pass, never
evaluated as code): ``{{oc}}``, ``{{expediente}}``, ``{{procedimiento}}``, ``{{renglon}}``,
``{{periodo}}``, ``{{servicio}}``, ``{{direccion_servicio}}``, ``{{cliente}}``,
``{{inicio}}``, ``{{fin}}``, ``{{total_os}}``, ``{{total_servicio}}``, ``{{mensual}}``,
``{{autorizacion}}`` (the customer authorization typed when invoicing).
