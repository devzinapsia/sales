from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    service_order_enabled = fields.Boolean(
        string="Service orders",
        help="Enables service orders (contracts with periods, service deliveries and capped "
        "invoicing) for this company.",
    )
    service_location_parent_id = fields.Many2one(
        "stock.location",
        string="Service locations parent",
        domain="[('company_id', 'in', [id, False]), ('usage', '=', 'view')]",
        check_company=True,
        help="Parent location under which the consumption location of each service "
        "(place of service) is created. Each service gets an inventory loss location: "
        "whatever is shipped to it is consumed on arrival.",
    )
