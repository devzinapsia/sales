from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    service_order_enabled = fields.Boolean(
        related="company_id.service_order_enabled",
        readonly=False,
        string="Service orders",
        help="Enables service orders (contracts with periods, service deliveries and capped "
        "invoicing) for this company.",
    )
    service_signature_required = fields.Boolean(
        related="company_id.service_signature_required",
        readonly=False,
        string="Signer and signature date required",
        help="The conformity of a service delivery requires who signed it and when.",
    )
    service_location_parent_id = fields.Many2one(
        related="company_id.service_location_parent_id",
        readonly=False,
        string="Service locations parent",
        domain="[('company_id', 'in', [company_id, False]), ('usage', '=', 'view')]",
        help="Parent location under which the consumption location of each service "
        "(place of service) is created. Each service gets an inventory loss location: "
        "whatever is shipped to it is consumed on arrival.",
    )
