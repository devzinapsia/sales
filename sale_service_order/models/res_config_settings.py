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
    service_traffic_yellow_days = fields.Integer(
        related="company_id.service_traffic_yellow_days",
        readonly=False,
        string="Yellow traffic light (days)",
        help="A service order turns yellow when this many days or fewer are left to its end.",
    )
    service_traffic_red_days = fields.Integer(
        related="company_id.service_traffic_red_days",
        readonly=False,
        string="Red traffic light (days)",
        help="A service order turns red when this many days or fewer are left to its end.",
    )
    service_unbilled_alert_months = fields.Integer(
        related="company_id.service_unbilled_alert_months",
        readonly=False,
        string="Alert after months without invoices",
        help="A valid service order without invoices for this many months raises an alert. "
        "Zero disables it.",
    )
    service_signature_required = fields.Boolean(
        related="company_id.service_signature_required",
        readonly=False,
        string="Signer and signature date required",
        help="The conformity of a service delivery requires who signed it and when.",
    )
    service_block_invoice_without_signature = fields.Boolean(
        related="company_id.service_block_invoice_without_signature",
        readonly=False,
        string="Block invoicing without conformity",
        help="Periods without signed conformity can't be invoiced, except by users with the "
        "permission to skip the block. Off: the invoice shows a warning and goes on.",
    )
    service_invoice_journal_id = fields.Many2one(
        related="company_id.service_invoice_journal_id",
        readonly=False,
        string="Service orders journal",
        domain="[('type', '=', 'sale'), ('company_id', '=', company_id)]",
        help="Default journal of the invoices of service orders, unless the order has its "
        "own invoicing journal (Other information tab). Empty: the usual sales journal.",
    )
    service_conformity_attachment_required = fields.Boolean(
        related="company_id.service_conformity_attachment_required",
        readonly=False,
        string="Signed delivery attachment required",
        help="Registering the conformity requires attaching the signed service delivery (PDF "
        "or photo).",
    )
    service_cost_center_plan_id = fields.Many2one(
        related="company_id.service_cost_center_plan_id",
        readonly=False,
        string="Cost center plan",
        domain="[('parent_id', '=', False)]",
        help="Root analytic plan of the cost centers. Its sub-plans are the business units "
        "and lines; each customer has a cost center account in a business line.",
    )
    service_cost_center_auto_create = fields.Boolean(
        related="company_id.service_cost_center_auto_create",
        readonly=False,
        string="Create cost centers automatically",
        help="When a confirmed service order finds no cost center for its customer in the "
        "business line of its service, one is created. Turn it on only after linking the "
        "existing cost centers with their customers, or duplicates will be created.",
    )
    service_cost_center_required = fields.Boolean(
        related="company_id.service_cost_center_required",
        readonly=False,
        string="Cost center required to confirm",
        help="A service order can be saved without cost center, but it can't be confirmed "
        "until one is set.",
    )
    service_location_account_id = fields.Many2one(
        related="company_id.service_location_account_id",
        readonly=False,
        string="Consumption account of the places of service",
        domain="[('company_ids', 'in', company_id)]",
        help="Account set on the consumption location created for each new place of service: "
        "the supplies shipped to it are booked as consumption in services.",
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
