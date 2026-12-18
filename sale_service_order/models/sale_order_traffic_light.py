from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import _, api, fields, models

TRAFFIC_LIGHT_SELECTION = [
    ("none", "Without traffic light"),
    ("green", "Green"),
    ("yellow", "Yellow"),
    ("red", "Red"),
    ("expired", "Bordeaux (expired)"),
    ("renewed", "Renewed"),
    ("not_renewed", "Not renewed"),
    ("closed", "Closed"),
]
# Colors that can be set by hand
MANUAL_COLORS = ("green", "yellow", "red", "expired")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    traffic_light = fields.Selection(
        TRAFFIC_LIGHT_SELECTION,
        string="Traffic light",
        compute="_compute_traffic_light",
        store=True,
        index=True,
        help="Expiration of the order: green with more days left than the yellow threshold, "
        "yellow and red below their thresholds, expired (bordeaux) when it ended without "
        "renewal. Renewed, not renewed and closed orders, and redeterminations, aren't "
        "followed. Refreshed every day.",
    )
    traffic_light_manual = fields.Selection(
        TRAFFIC_LIGHT_SELECTION,
        string="Manual traffic light",
        copy=False,
        readonly=True,
        tracking=True,
        help="Set by hand (special permission 4); empty means automatic.",
    )
    traffic_light_notified = fields.Selection(
        TRAFFIC_LIGHT_SELECTION,
        copy=False,
        readonly=True,
        help="Technical: last color notified, so each change is notified once.",
    )
    service_days_to_end = fields.Integer(
        string="Days to end",
        compute="_compute_traffic_light",
        store=True,
        help="Days left to the end of the validity; negative when it already ended.",
    )
    service_uses_traffic_light = fields.Boolean(
        related="service_order_type_id.uses_traffic_light",
    )
    traffic_light_legend = fields.Char(
        string="Traffic light legend",
        compute="_compute_traffic_light_legend",
    )
    service_not_renewed = fields.Boolean(
        string="Not renewed", copy=False, readonly=True, tracking=True
    )
    service_not_renewed_reason = fields.Text(
        string="Not renewed reason", copy=False, readonly=True
    )
    service_unbilled_alert = fields.Boolean(
        string="Unbilled for months",
        copy=False,
        readonly=True,
        index=True,
        help="The valid order has no invoice for the number of months set in the settings.",
    )

    @api.depends(
        "state",
        "is_service_order",
        "service_end_date",
        "service_renewed",
        "service_not_renewed",
        "service_closed_from",
        "traffic_light_manual",
        "service_order_type_id.uses_traffic_light",
        "company_id.service_traffic_yellow_days",
        "company_id.service_traffic_red_days",
    )
    def _compute_traffic_light(self):
        today = fields.Date.context_today(self)
        for order in self:
            # An order closed early ends the day before its closing month
            end = order.service_end_date
            if end and order.service_closed_from:
                end = min(end, order.service_closed_from - relativedelta(days=1))
            order.service_days_to_end = (end - today).days if end else 0
            if (
                not order.is_service_order
                or order.state != "sale"
                or not order.service_order_type_id.uses_traffic_light
                or not order.service_end_date
            ):
                order.traffic_light = "none"
            elif order.service_renewed:
                order.traffic_light = "renewed"
            elif order.service_not_renewed:
                order.traffic_light = "not_renewed"
            elif order.service_closed_from and order.service_closed_from <= today:
                # Closed early (e.g. replaced by the final order): nothing left to follow
                order.traffic_light = "closed"
            elif order.traffic_light_manual:
                order.traffic_light = order.traffic_light_manual
            else:
                days = order.service_days_to_end
                company = order.company_id
                if days < 0:
                    order.traffic_light = "expired"
                elif days <= company.service_traffic_red_days:
                    order.traffic_light = "red"
                elif days <= company.service_traffic_yellow_days:
                    order.traffic_light = "yellow"
                else:
                    order.traffic_light = "green"

    @api.depends("company_id.service_traffic_yellow_days", "company_id.service_traffic_red_days")
    def _compute_traffic_light_legend(self):
        for order in self:
            company = order.company_id or self.env.company
            order.traffic_light_legend = _(
                "Green: more than %(yellow)s days to the end. Yellow: %(yellow)s days or "
                "fewer. Red: %(red)s days or fewer. Bordeaux: ended without renewal.",
                yellow=company.service_traffic_yellow_days,
                red=company.service_traffic_red_days,
            )

    # === ACTION METHODS === #

    def action_service_traffic_light(self):
        self.ensure_one()
        self._check_service_group("sale_service_order.group_service_order_traffic_light")
        return {
            "type": "ir.actions.act_window",
            "name": _("Traffic light"),
            "res_model": "sale.service.order.traffic.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    # === CRON METHODS === #

    @api.model
    def _cron_service_order_alerts(self):
        """Daily refresh of the traffic light, the problem periods and the unbilled alert,
        one company at a time. Idempotent: each change is notified once (the last notified
        color and the unbilled flag are stored), so running it twice a day notifies nothing
        new."""
        companies = self.env["res.company"].search([("service_order_enabled", "=", True)])
        for company in companies:
            self.with_company(company)._service_refresh_alerts(company)

    def _service_refresh_alerts(self, company):
        orders = self.search(
            [("is_service_order", "=", True), ("state", "=", "sale"), ("company_id", "=", company.id)]
        )
        periods = self.env["sale.service.order.period"].search(
            [("company_id", "=", company.id), ("closed", "=", False),
             ("state", "in", ("pending_delivery", "pending_signature", "pending_invoice"))]
        )
        periods._compute_is_problem()
        orders._compute_traffic_light()
        orders._compute_service_problem()
        orders._service_notify_traffic_light()
        orders._service_check_unbilled(company)

    def _service_notify_traffic_light(self):
        for order in self:
            color = order.traffic_light
            if color == (order.traffic_light_notified or "none"):
                continue
            order.traffic_light_notified = color
            # A new color replaces the alert of the previous one; renewed or not renewed
            # orders (and green ones) need no alert at all
            order._service_clear_alert_activities()
            if color in ("none", "green", "renewed", "not_renewed", "closed") and not order.traffic_light_manual:
                continue
            order._service_alert_traffic_light(color)

    def _service_alert_traffic_light(self, color):
        self.ensure_one()
        # Alerts are written in the language of the salesperson who receives them (the
        # cron runs without a user language)
        order = self.with_context(lang=self.user_id.lang or self.env.user.lang)
        labels = dict(order._fields["traffic_light"]._description_selection(order.env))
        if order.service_days_to_end < 0:
            summary = order.env._(
                "%(order)s: traffic light %(color)s (ended %(days)s days ago)",
                order=order.name,
                color=labels[color],
                days=-order.service_days_to_end,
            )
        else:
            summary = order.env._(
                "%(order)s: traffic light %(color)s (%(days)s days to end)",
                order=order.name,
                color=labels[color],
                days=order.service_days_to_end,
            )
        order._service_alert(summary)

    def _service_clear_alert_activities(self):
        activity_type = self.env.ref(
            "sale_service_order.mail_activity_type_service_order_alert", raise_if_not_found=False
        )
        if not activity_type:
            return
        # sudo: alert activities are system bookkeeping of the order, whoever triggers it
        self.sudo().activity_ids.filtered(
            lambda a: a.activity_type_id == activity_type
        ).unlink()

    def _service_check_unbilled(self, company):
        months = company.service_unbilled_alert_months
        if months <= 0:
            return
        today = fields.Date.context_today(self)
        limit = today + relativedelta(months=-months, day=1)
        for order in self:
            valid = order.service_start_date and order.service_start_date <= limit and (
                order.service_end_date and order.service_end_date >= limit
            )
            invoiced = any(
                p.invoiced_amount and p.date_from >= limit for p in order.service_period_ids
            )
            alert = bool(valid and not invoiced)
            if alert == order.service_unbilled_alert:
                continue
            order.service_unbilled_alert = alert
            if alert:
                lang_order = order.with_context(lang=order.user_id.lang or self.env.user.lang)
                order._service_alert(
                    lang_order.env._(
                        "%(order)s has no invoices for %(months)s months.",
                        order=order.name,
                        months=months,
                    )
                )

    def _service_alert(self, summary):
        """Activity for the salesperson and a message to the contacts to notify."""
        self.ensure_one()
        if self.user_id:
            self.activity_schedule(
                "sale_service_order.mail_activity_type_service_order_alert",
                summary=summary,
                user_id=self.user_id.id,
            )
        partners = self.notify_partner_ids | self.user_id.partner_id
        self.message_post(
            body=Markup("<p>%s</p>") % summary,
            partner_ids=partners.ids,
            subtype_xmlid="mail.mt_comment",
        )
