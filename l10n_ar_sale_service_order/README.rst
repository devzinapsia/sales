================================
Órdenes de servicios (Argentina)
================================

.. |badge1| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3

|badge1|

Glue between ``sale_service_order`` and the Argentinean localization: the invoices created
from the periods of a service order carry the ARCA service dates
(``l10n_ar_afip_service_start`` / ``l10n_ar_afip_service_end``) of the period, clipped by the
validity of the order in its first and last months.

It installs automatically when both modules are installed.

This version of the module is for Odoo 20.0.

**Table of contents**

.. contents::
   :local:

Configuration
=============

No configuration is needed.

Usage
=====

Invoice the periods of a service order as usual: the service dates of each invoice are the
dates of its period.

Bug Tracker
===========

Bugs are tracked on `GitHub Issues <https://github.com/devzinapsia/sales/issues>`_.

Credits
=======

Authors
-------

* Zinapsia
