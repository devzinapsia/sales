from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    service_business_line_id = fields.Many2one(
        "account.analytic.plan",
        string="Business line",
        help="Analytic sub-plan of the cost center plan where this service belongs (e.g. "
        "Limpieza Integral). Service orders of this service find or create the cost center of "
        "the customer in it.",
    )
