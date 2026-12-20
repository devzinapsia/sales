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
