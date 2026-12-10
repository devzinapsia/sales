from odoo import Command, SUPERUSER_ID, api


def migrate(cr, version):
    """The standard order types are noupdate data: apply the behavior confirmed by the
    customer on 2026-12-10 to databases that already had them."""
    env = api.Environment(cr, SUPERUSER_ID, {})

    def ref(name):
        return env.ref(f"sale_service_order.{name}", raise_if_not_found=False)

    traditional = ref("service_order_type_traditional")
    if traditional:
        traditional.replaces_linked_order = False
    renewable = env["sale.service.order.type"]
    for name in (
        "service_order_type_traditional",
        "service_order_type_traditional_no_delivery",
        "service_order_type_extension",
        "service_order_type_extraordinary_extension",
        "service_order_type_expansion",
    ):
        renewable |= ref(name) or env["sale.service.order.type"]
    for name in (
        "service_order_type_extension",
        "service_order_type_extraordinary_extension",
        "service_order_type_expansion",
        "service_order_type_redetermination",
    ):
        order_type = ref(name)
        if order_type and not order_type.allowed_linked_type_ids:
            order_type.allowed_linked_type_ids = [Command.set(renewable.ids)]
