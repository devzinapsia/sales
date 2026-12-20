from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_service_location = fields.Boolean(
        string="Place of service",
        copy=False,
        index=True,
        tracking=True,
        help="This delivery address is a place where the company renders a service for the "
        "customer (e.g. a hospital or an office). A consumption location is created for it "
        "automatically, so supplies shipped to the service are consumed on arrival.",
    )

    service_invoice_by_location = fields.Boolean(
        string="Invoice by place of service",
        help="Service orders of this customer are invoiced with one invoice per place of "
        "service, addressed to the place (the tax data and the receivable stay the "
        "customer's). Unchecked, one invoice per order gathers every place. Each order can "
        "change it while it has no invoices.",
    )

    # === CONSTRAINT METHODS === #

    @api.constrains("is_service_location", "type", "parent_id")
    def _check_service_location_address(self):
        for partner in self.filtered("is_service_location"):
            if not partner.parent_id or partner.type != "delivery":
                raise ValidationError(
                    _(
                        "%(partner)s can't be a place of service: a place of service must be a "
                        "delivery address of a customer.",
                        partner=partner.display_name,
                    )
                )

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        partners.filtered("is_service_location")._sync_service_location()
        return partners

    def write(self, vals):
        res = super().write(vals)
        if {"is_service_location", "name", "active"} & set(vals):
            # Renaming or archiving an address from a company without service orders must not
            # fail: only turning the flag on requires the configuration.
            self.filtered("is_service_location")._sync_service_location(
                raise_if_unconfigured="is_service_location" in vals
            )
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used_service_location(self):
        for partner in self.filtered("is_service_location"):
            if partner._service_location_is_used():
                raise UserError(
                    _(
                        "The place of service %(partner)s has movements (shipments, service "
                        "orders, service deliveries or invoices), so it can't be deleted. "
                        "Archive it instead.",
                        partner=partner.display_name,
                    )
                )

    # === BUSINESS METHODS === #

    def _service_location_is_used(self):
        """Whether this place of service already has history that must be kept. Extended
        when service deliveries and invoices are linked to the place of service."""
        self.ensure_one()
        # sudo: the check must see every company's shipments and service orders, not only
        # those the current user can read, otherwise a user restricted to one company could
        # delete a place of service used by another one.
        location = self.sudo().property_stock_customer
        if location.usage == "inventory" and self.sudo().env["stock.move"].search_count(
            [("location_dest_id", "=", location.id)], limit=1
        ):
            return True
        return bool(
            self.sudo().env["sale.order.line"].search_count(
                [("service_location_id", "=", self.id)], limit=1
            )
            or self.sudo().env["sale.service.delivery"].search_count(
                [("service_location_id", "=", self.id)], limit=1
            )
        )

    def _sync_service_location(self, raise_if_unconfigured=True):
        """Create (or link) the consumption location of each place of service in the current
        company, keep its name in sync with the address name and its active flag in sync
        with the address.

        A location already set as the customer location of the address is kept when it hangs
        from the configured parent, so the services loaded before this module (address +
        location created separately) are reused as they are."""
        company = self.env.company
        parent = company.service_location_parent_id
        if not parent:
            if not raise_if_unconfigured:
                return
            raise UserError(
                _(
                    "Set the service locations parent in Sales settings for %(company)s before "
                    "creating places of service.",
                    company=company.name,
                )
            )
        # sudo: places of service are created by contract users, who usually have no
        # inventory administration rights; the sudo is limited to finding/creating the
        # service's own consumption location under the configured parent and to setting the
        # address's customer location, which is what an administrator does by hand today.
        Location = self.env["stock.location"].sudo().with_context(active_test=False)
        for partner in self:
            partner_sudo = partner.sudo().with_company(company)
            location = partner_sudo.property_stock_customer
            if not (location and location.location_id == parent):
                location = Location.search(
                    [
                        ("location_id", "=", parent.id),
                        ("name", "=", partner.name),
                        ("usage", "=", "inventory"),
                        ("company_id", "in", [company.id, False]),
                    ],
                    limit=1,
                )
                if not location:
                    location = Location.create(
                        {
                            "name": partner.name,
                            "location_id": parent.id,
                            "usage": "inventory",
                            "company_id": company.id,
                        }
                    )
                partner_sudo.property_stock_customer = location
            location_vals = {}
            if company.service_location_account_id and not location.valuation_account_id:
                location_vals["valuation_account_id"] = company.service_location_account_id.id
            if location.name != partner.name:
                location_vals["name"] = partner.name
            if location.active != partner.active:
                location_vals["active"] = partner.active
            if location_vals:
                location.write(location_vals)
