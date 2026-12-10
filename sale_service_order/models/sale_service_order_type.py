from odoo import fields, models


class SaleServiceOrderType(models.Model):
    _name = "sale.service.order.type"
    _description = "Service order type"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(
        help="Technical code, used to recognize the standard types from code and imports.",
    )
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        index=True,
        help="Leave empty to share the type among all companies.",
    )
    description = fields.Text(translate=True)
    requires_delivery = fields.Boolean(
        string="Requires service deliveries",
        default=True,
        help="Each place of service needs a service delivery per period, and the period needs "
        "its signed conformity. Redeterminations don't.",
    )
    uses_traffic_light = fields.Boolean(
        string="Expiration traffic light",
        default=True,
        help="The order takes part in the expiration traffic light and its alerts. "
        "Redeterminations don't: the order they redetermine does.",
    )
    requires_linked_order = fields.Boolean(
        string="Requires linked order",
        help="The order must point to the purchase order it extends or redetermines, either "
        "as a service order or as a plain number when the original isn't loaded.",
    )
    replaces_linked_order = fields.Boolean(
        string="Replaces linked order",
        help="When confirmed, the linked order leaves the expiration traffic light because it "
        "has been renewed (e.g. an extension).",
    )
    allowed_linked_type_ids = fields.Many2many(
        "sale.service.order.type",
        "sale_service_order_type_allowed_linked_rel",
        "type_id",
        "linked_type_id",
        string="Created over",
        help="Types of the order this one can be linked to. Leave empty to allow any type.",
    )
    invoice_separately = fields.Boolean(
        string="Invoiced separately",
        help="Informative: the order adjusts the amount of another contract and is invoiced on "
        "its own invoices, apart from the contract it adjusts.",
    )

    _code_company_uniq = models.Constraint(
        "UNIQUE(code, company_id)",
        "The code of a service order type must be unique per company.",
    )
