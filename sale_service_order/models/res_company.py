from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    service_order_enabled = fields.Boolean(
        string="Service orders",
        help="Enables service orders (contracts with periods, service deliveries and capped "
        "invoicing) for this company.",
    )
    service_signature_required = fields.Boolean(
        string="Signer and signature date required",
        default=True,
        help="The conformity of a service delivery requires who signed it and when.",
    )
    service_block_invoice_without_signature = fields.Boolean(
        string="Block invoicing without conformity",
        help="Periods without signed conformity can't be invoiced, except by users with the "
        "permission to skip the block. Off: the invoice shows a warning and goes on.",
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
