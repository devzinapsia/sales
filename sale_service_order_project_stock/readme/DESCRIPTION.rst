Glue between ``sale_service_order`` and ``project_stock_account``: when supplies are
shipped to a place of service, the shipment proposes the project of the service order in
force at that place, so the analytic costs of the shipment reach the cost center of the
order.

* Only for operation types with **Analytic costs**.
* The order must be confirmed, include the place in one of its items, and be in force on
  the scheduled date (between start and end, and not closed).
* With no order, or more than one order in force at the place (e.g. two business lines at
  the same hospital), nothing is proposed and the user picks the project.
* A project already set on the shipment is never replaced.

This version of the module is for Odoo 20.0.
