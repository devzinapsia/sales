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
