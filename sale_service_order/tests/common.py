from odoo import Command, fields
from odoo.tests import TransactionCase, new_test_user


class ServiceOrderCommon(TransactionCase):
    """Fictitious data with the structure of the first real case: an original order of 24
    months with two items for the same place, and an extension of 12 months."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.parent_location = cls.env["stock.location"].create(
            {"name": "Services to customers (test)", "usage": "view", "company_id": cls.company.id}
        )
        cls.company.write(
            {
                "service_order_enabled": True,
                "service_location_parent_id": cls.parent_location.id,
            }
        )
        # The core tests describe the behaviour without a pre-printed delivery book; a
        # localization module may have set one as the company default in this database
        if "service_delivery_picking_type_id" in cls.company._fields:
            cls.company.service_delivery_picking_type_id = False
        cls.customer = cls.env["res.partner"].create(
            {"name": "Hospital de Prueba", "is_company": True, "vat": False}
        )
        cls.place = cls.env["res.partner"].create(
            {
                "name": "Hospital de Prueba - Sede central",
                "parent_id": cls.customer.id,
                "type": "delivery",
                "street": "Calle 1 N° 100",
                "city": "La Plata",
                "is_service_location": True,
            }
        )
        cls.service_product = cls.env["product.product"].create(
            {
                "name": "Hospital cleaning service",
                "type": "service",
                "sale_ok": True,
                "invoice_policy": "order",
                "description_sale": "Servicio de limpieza hospitalaria",
                "list_price": 1.0,
                # One VAT tax per line: the Argentinean localization requires it
                "taxes_id": [Command.set(cls._get_sale_vat_tax().ids)],
            }
        )
        # A plain sale journal: tests must never reach an electronic invoicing web service
        # of the database they run on
        journal_vals = {
            "name": "Service orders (test)",
            "code": "SOTST",
            "type": "sale",
            "company_id": cls.company.id,
        }
        if "l10n_latam_use_documents" in cls.env["account.journal"]._fields:
            journal_vals["l10n_latam_use_documents"] = False
        cls.sale_journal = cls.env["account.journal"].create(journal_vals)
        cls.type_traditional =cls.env.ref("sale_service_order.service_order_type_traditional")
        cls.type_extension = cls.env.ref("sale_service_order.service_order_type_extension")
        cls.type_redetermination = cls.env.ref(
            "sale_service_order.service_order_type_redetermination"
        )
        cls.user_create = new_test_user(
            cls.env,
            login="so_creator",
            groups="sale_service_order.group_service_order_user,sale_service_order.group_service_order_create",
            company_id=cls.company.id,
        )
        cls.user_plain = new_test_user(
            cls.env,
            login="so_user",
            groups="sale_service_order.group_service_order_user",
            company_id=cls.company.id,
        )

    @classmethod
    def _get_sale_vat_tax(cls):
        """VAT included in the price, as in the purchase orders of public bodies (final
        prices): the caps of service orders are amounts with taxes."""
        tax = cls.company.account_sale_tax_id
        if not tax:
            tax = cls.env["account.tax"].search(
                [("type_tax_use", "=", "sale"), ("company_id", "=", cls.company.id)], limit=1
            )
        if tax and not tax.price_include:
            tax = tax.copy({"name": "%s (included)" % tax.name, "price_include_override": "tax_included"})
        return tax

    @classmethod
    def _create_service_order(cls, order_type=None, start="2024-12-01", end="2026-11-30", **vals):
        values = {
            "is_service_order": True,
            "partner_id": cls.customer.id,
            "service_order_type_id": (order_type or cls.type_traditional).id,
            "client_order_ref": "100-0001-OC24",
            "journal_id": cls.sale_journal.id,
            "service_product_id": cls.service_product.id,
            "service_start_date": fields.Date.to_date(start),
            "service_end_date": fields.Date.to_date(end),
            "order_line": [
                Command.create(
                    {
                        "service_item_number": "1",
                        "service_location_id": cls.place.id,
                        "product_id": cls.service_product.id,
                        "price_unit": 61826341.50,
                    }
                ),
                Command.create(
                    {
                        "service_item_number": "2",
                        "service_location_id": cls.place.id,
                        "product_id": cls.service_product.id,
                        "price_unit": 18547902.45,
                    }
                ),
            ],
        }
        values.update(vals)
        return cls.env["sale.order"].create(values)
