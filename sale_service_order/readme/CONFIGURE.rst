#. In *Sales > Configuration > Settings*, block *Service orders*, enable **Service orders**
   for the company and set:

   * **Service locations parent**: the view location under which each place of service
     gets its consumption location (e.g. *Servicios a clientes*).
   * **Expiration traffic light**: days for yellow (60) and red (30), and the months without
     invoices that raise an alert (2).
   * **Signer and signature date required** (on by default) and **Block invoicing without
     conformity** (off by default).
   * **Cost centers**: the root analytic plan of the cost centers, and **Create cost centers
     automatically** (leave it off until the existing cost centers are linked to their
     customers).

#. On the service products, set the **Business line** (an analytic sub-plan of the cost
   center plan, e.g. *Limpieza Integral*).
#. Review the order types in *Sales > Service orders > Service order types*.
#. Assign the groups in the user form (*Sales* section): *Service orders* (read only or
   user), *invoicing*, and the special permissions each person needs. The cross control
   between who loads, who signs off and who invoices depends on that assignment; the code
   doesn't check that different people do each step. Suggested roles:

   * Contracts: create.
   * Contracts supervisor: the *supervisor* group (permissions 1 to 5).
   * Operations: user.
   * Conformity: conformity.
   * Invoicing: invoicing (plus discounts if they authorize them).
   * Delivery books: delivery books.
   * Management: read only.
