from odoo import _, fields, models, tools
from odoo.exceptions import UserError

ALERT_SELECTION = [
    ("pending_delivery", "Places without service delivery"),
    ("pending_signature", "Service deliveries without conformity"),
    ("signed_not_invoiced", "Signed periods not invoiced"),
    ("traffic_green", "Orders in green"),
    ("traffic_yellow", "Orders in yellow"),
    ("traffic_red", "Orders in red"),
    ("traffic_expired", "Orders in bordeaux (expired without renewal)"),
    ("unbilled", "Orders without invoices for months"),
    ("conformity_warning", "Invoices with conformity warning"),
    ("outside_order", "Invoices outside service orders"),
]


class SaleServiceOrderAlert(models.Model):
    """Operational dashboard of service orders: one row per company and alert, with the
    number of records to look at. A read-only SQL view: its query is static (no user
    input), and the records it counts keep their own access rules when opened."""

    _name = "sale.service.order.alert"
    _description = "Service order alert"
    _auto = False
    _order = "sequence"

    company_id = fields.Many2one("res.company", readonly=True)
    alert = fields.Selection(ALERT_SELECTION, readonly=True)
    sequence = fields.Integer(readonly=True)
    record_count = fields.Integer(string="Records", readonly=True)
    name = fields.Char(string="Alert", compute="_compute_name")
    detail = fields.Char(compute="_compute_name")
    color = fields.Char(compute="_compute_name", help="Technical: color class of the card.")

    def _compute_name(self):
        labels = dict(self._fields["alert"]._description_selection(self.env))
        colors = {
            "traffic_green": "success",
            "traffic_yellow": "warning",
            "traffic_red": "danger",
            "traffic_expired": "bordeaux",
        }
        for alert in self:
            company = alert.company_id
            yellow = company.service_traffic_yellow_days
            red = company.service_traffic_red_days
            details = {
                "pending_delivery": _("Periods already started without their service delivery."),
                "pending_signature": _("Issued service deliveries waiting for the signed copy."),
                "signed_not_invoiced": _("Finished periods with conformity, ready to invoice."),
                "traffic_green": _("More than %s days to the end.", yellow),
                "traffic_yellow": _("%s days or fewer to the end.", yellow),
                "traffic_red": _("%s days or fewer to the end.", red),
                "traffic_expired": _("Ended without being renewed or marked as not renewed."),
                "unbilled": _(
                    "Valid orders without invoices for %s months.",
                    company.service_unbilled_alert_months,
                ),
                "conformity_warning": _("Posted invoices issued without signed conformity."),
                "outside_order": _(
                    "Invoices posted by hand for customers with service orders to invoice."
                ),
            }
            alert.name = labels.get(alert.alert, "")
            if alert.alert == "unbilled":
                alert.name = _(
                    "Orders without invoices for %s months", company.service_unbilled_alert_months
                )
            alert.detail = details.get(alert.alert, "")
            alert.color = colors.get(alert.alert) or (
                "danger" if alert.record_count else "secondary"
            )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        alerts = ", ".join(
            "('%s', %d)" % (key, index) for index, (key, __) in enumerate(ALERT_SELECTION)
        )
        # `alerts` is built from the constant ALERT_SELECTION above, never from user input
        self.env.cr.execute(
            f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                WITH alerts(alert, sequence) AS (VALUES {alerts}),
                counts AS (
                    SELECT p.company_id, 'pending_delivery' AS alert, count(*) AS cnt
                      FROM sale_service_order_period p
                     WHERE p.state = 'pending_delivery' AND p.date_from <= CURRENT_DATE
                     GROUP BY p.company_id
                    UNION ALL
                    SELECT d.company_id, 'pending_signature', count(*)
                      FROM sale_service_delivery d
                     WHERE d.state = 'issued'
                     GROUP BY d.company_id
                    UNION ALL
                    SELECT p.company_id, 'signed_not_invoiced', count(*)
                      FROM sale_service_order_period p
                      JOIN sale_order o ON o.id = p.order_id
                      JOIN sale_service_order_type t ON t.id = o.service_order_type_id
                     WHERE p.state = 'pending_invoice' AND t.requires_delivery
                       AND p.date_to < CURRENT_DATE
                     GROUP BY p.company_id
                    UNION ALL
                    SELECT o.company_id, 'traffic_' || o.traffic_light, count(*)
                      FROM sale_order o
                     WHERE o.is_service_order AND o.state = 'sale'
                       AND o.traffic_light IN ('green', 'yellow', 'red', 'expired')
                     GROUP BY o.company_id, o.traffic_light
                    UNION ALL
                    SELECT o.company_id, 'unbilled', count(*)
                      FROM sale_order o
                     WHERE o.is_service_order AND o.state = 'sale' AND o.service_unbilled_alert
                     GROUP BY o.company_id
                    UNION ALL
                    SELECT m.company_id, 'conformity_warning', count(*)
                      FROM account_move m
                     WHERE m.service_conformity_warning IS NOT NULL AND m.state = 'posted'
                     GROUP BY m.company_id
                    UNION ALL
                    SELECT m.company_id, 'outside_order', count(*)
                      FROM account_move m
                     WHERE m.service_outside_order_warning IS NOT NULL AND m.state = 'posted'
                     GROUP BY m.company_id
                )
                SELECT row_number() OVER (ORDER BY c.id, a.sequence) AS id,
                       c.id AS company_id,
                       a.alert,
                       a.sequence,
                       COALESCE(SUM(k.cnt), 0) AS record_count
                  FROM res_company c
                 CROSS JOIN alerts a
                  LEFT JOIN counts k ON k.company_id = c.id AND k.alert = a.alert
                 WHERE c.service_order_enabled
                 GROUP BY c.id, a.alert, a.sequence
            )
            """
        )

    def action_open(self):
        """Open the records behind the alert, with their own access rules."""
        self.ensure_one()
        self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_readonly")
        company_domain = [("company_id", "=", self.company_id.id)]
        actions = {
            "pending_delivery": (
                "sale_service_order.action_service_order_periods",
                [("state", "=", "pending_delivery"), ("date_from", "<=", fields.Date.context_today(self))],
            ),
            "pending_signature": (
                "sale_service_order.action_service_deliveries",
                [("state", "=", "issued")],
            ),
            "signed_not_invoiced": (
                "sale_service_order.action_service_order_periods",
                [("state", "=", "pending_invoice"), ("requires_delivery", "=", True),
                 ("date_to", "<", fields.Date.context_today(self))],
            ),
            "traffic_green": ("sale_service_order.action_service_orders", [("traffic_light", "=", "green")]),
            "traffic_yellow": ("sale_service_order.action_service_orders", [("traffic_light", "=", "yellow")]),
            "traffic_red": ("sale_service_order.action_service_orders", [("traffic_light", "=", "red")]),
            "traffic_expired": ("sale_service_order.action_service_orders", [("traffic_light", "=", "expired")]),
            "unbilled": ("sale_service_order.action_service_orders", [("service_unbilled_alert", "=", True)]),
            "conformity_warning": (
                "account.action_move_out_invoice_type",
                [("service_conformity_warning", "!=", False), ("state", "=", "posted")],
            ),
            "outside_order": (
                "account.action_move_out_invoice_type",
                [("service_outside_order_warning", "!=", False), ("state", "=", "posted")],
            ),
        }
        if self.alert not in actions:
            raise UserError(_("Unknown alert."))
        xmlid, domain = actions[self.alert]
        action = self.env["ir.actions.act_window"]._for_xml_id(xmlid)
        action["domain"] = domain + company_domain + (
            [("is_service_order", "=", True)] if action["res_model"] == "sale.order" else []
        )
        action["context"] = {"create": False}
        action["name"] = self.name
        return action
