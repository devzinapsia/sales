from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Caps move from untaxed amounts to amounts with taxes included (the purchase orders of
    public bodies carry final prices): recompute the period amounts, the amounts invoiced
    outside the order and the balances. Users with both the billing and the contracts
    roles get the new administrator role."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Period = env["sale.service.order.period"]
    periods = Period.search([])
    for line in periods.order_line_id:
        ratio = (line.price_total / line.price_subtotal) if line.price_subtotal else 1.0
        for period in line.service_period_ids:
            vals = {"amount_cap": line.currency_id.round(line.price_reduce_taxinc * period.months)}
            if period.outside_amount:
                vals["outside_amount"] = line.currency_id.round(period.outside_amount * ratio)
            period.write(vals)
    periods.order_line_id._adjust_service_period_rounding()
    periods._compute_invoiced_amount()
    periods._compute_state()

    billing = env.ref("sale_service_order.group_service_order_invoice")
    contracts = env.ref("sale_service_order.group_service_order_supervisor")
    manager = env.ref("sale_service_order.group_service_order_manager")
    users = billing.all_user_ids & contracts.all_user_ids
    if users:
        manager.write({"user_ids": [(4, user.id) for user in users]})
