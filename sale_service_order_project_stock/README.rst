====================================================
Órdenes de servicio - Proyecto en envíos a servicios
====================================================

.. |badge1| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3

|badge1|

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

**Table of contents**

.. contents::
   :local:

Configuration
=============

#. In *Inventory > Configuration > Operation types*, tick **Analytic costs** on the
   operation types that ship supplies to the services, and on the receipts of the same
   warehouses (returns from the services use them).
#. Mark the delivery addresses of the services as **Place of service**.

Usage
=====

#. Create the shipment and choose the place of service as contact: the project of the
   service order in force is filled in.
#. When no order or more than one order is in force at the place, nothing is filled in
   and a warning (it doesn't block) asks to choose the project. With orders in force, the
   project can only be chosen among theirs. The warning also shows when the delivery
   address is the customer instead of a place of service.
#. Validate: the analytic lines of the shipment carry the project and the cost center of
   the order.

Bug Tracker
===========

Bugs are tracked on `GitHub Issues <https://github.com/devzinapsia/sales/issues>`_.

Credits
=======

Authors
~~~~~~~

* Zinapsia
