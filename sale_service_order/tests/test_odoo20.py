from odoo import Command
from odoo.tests import Form, HttpCase, new_test_user, tagged

from .common import ServiceOrderCommon

# Runs a scenario in the page: until() waits for a condition, and any error
# is reported as a failure of the test.
BROWSER_CODE = """
(async () => {
    const until = async (check, what) => {
        for (let attempt = 0; attempt < 200; attempt++) {
            const result = check();
            if (result) {
                return result;
            }
            await new Promise((resolve) => setTimeout(resolve, 50));
        }
        throw new Error("Timeout: " + what);
    };
    const byText = (selector, text) =>
        [...document.querySelectorAll(selector)].find((el) => el.textContent.includes(text));
    try {
        %s
        console.log("test successful");
    } catch (error) {
        console.error("Scenario failed: " + error.message);
    }
})();
"""


@tagged("post_install", "-at_install")
class TestOdoo20(ServiceOrderCommon):

    def test_views_load(self):
        views = self.env["ir.ui.view"].browse(self.env["ir.model.data"].sudo().search([
            ("module", "=", "sale_service_order"), ("model", "=", "ir.ui.view"),
        ]).mapped("res_id"))
        self.assertTrue(views)
        for view in views.filtered("model"):
            root = view if view.mode == "primary" else view.inherit_id
            self.env[view.model].get_view(root.id, root.type)

    def test_operator_works_on_every_service_order(self):
        """An operator who only sees their own quotations works on the service orders of
        every salesperson, and still not on the sales of others."""
        order = self._create_service_order(user_id=self.user_create.id)
        sale = self.env["sale.order"].create({
            "partner_id": self.customer.id, "user_id": self.user_create.id,
            "order_line": [Command.create({"product_id": self.service_product.id})],
        })
        for record in (order, order.order_line[0]):
            for operation in ("read", "write", "create"):
                self.assertTrue(record.with_user(self.user_plain).has_access(operation), (record, operation))
        self.assertFalse(sale.with_user(self.user_plain).has_access("read"))
        self.assertFalse(sale.with_user(self.user_plain).has_access("write"))

    def test_readonly_role_only_reads_service_orders(self):
        reader = new_test_user(self.env, "so_reader", groups="sale_service_order.group_service_order_readonly")
        order = self._create_service_order()
        self.assertEqual(order.with_user(reader).name, order.name)
        for operation in ("write", "create", "unlink"):
            self.assertFalse(order.with_user(reader).has_access(operation))
            self.assertFalse(order.order_line[0].with_user(reader).has_access(operation))

    def test_monthly_price_kept_when_the_customer_changes(self):
        """The new customer has another price list: Odoo reprices the lines of a sale, but
        the price of a service order is the one of the purchase order."""
        pricelist = self.env["product.pricelist"].create({
            "name": "Other list",
            "item_ids": [Command.create({"applied_on": "3_global", "compute_price": "fixed", "fixed_price": 5.0})],
        })
        customer = self.env["res.partner"].create({
            "name": "Otro organismo", "specific_property_product_pricelist": pricelist.id,
        })
        self.env.user.group_ids += self.env.ref("product.group_product_pricelist")
        order = self._create_service_order()
        prices = order.order_line.mapped("price_unit")
        with Form(order, view="sale_service_order.view_order_form_service_order") as form:
            form.partner_id = customer
        self.assertEqual(order.pricelist_id, pricelist)
        self.assertEqual(order.order_line.mapped("price_unit"), prices)

    def test_invoice_prints_only_the_text_of_the_order(self):
        order = self._create_service_order(invoice_text_default="Limpieza {{periodo}}")
        order.action_confirm()
        period = order.service_period_ids.sorted("date_from")[:1]
        invoice = order._create_service_invoices({period: period.balance})
        line = invoice.invoice_line_ids
        self.assertTrue(line.name.startswith("Limpieza "))
        self.assertEqual(line.label, line.name)
        # Any other line keeps the label of Odoo
        other = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.customer.id, "journal_id": self.sale_journal.id,
            "invoice_line_ids": [Command.create({"product_id": self.service_product.id, "name": "Limpieza"})],
        }).invoice_line_ids
        self.assertIn(self.service_product.name, other.label)

    def test_item_with_one_text_takes_the_other(self):
        order = self._create_service_order()
        line = self.env["sale.order.line"].create({
            "order_id": order.id, "product_id": self.service_product.id,
            "service_location_id": self.place.id, "invoice_text": "Own text",
        })
        self.assertEqual(line.invoice_text, "Own text")
        self.assertEqual(line.delivery_text, order.delivery_text_default)

    def test_place_of_service_needs_no_tax_id_on_the_customer(self):
        """Odoo 20 only takes as companies the contacts with a tax ID: the option of the
        customer is shown to every customer, not to their addresses."""
        with Form(self.customer) as form:
            form.service_invoice_by_location = True
        self.assertTrue(self.customer.service_invoice_by_location)


@tagged("post_install", "-at_install")
class TestScreens(ServiceOrderCommon, HttpCase):

    def test_service_order_form(self):
        """The chatter goes below the form and the upload of quotations isn't offered."""
        user = new_test_user(
            self.env, "so_screen", groups="sale_service_order.group_service_order_manager",
            company_id=self.company.id,
        )
        if "color_scheme" in user._fields:  # Enterprise only
            user.res_users_settings_id.color_scheme = "light"
        order = self._create_service_order()
        order.action_confirm()
        action = self.env.ref("sale_service_order.action_service_orders")
        self.browser_js("/odoo/action-%s/%s" % (action.id, order.id), BROWSER_CODE % """
            await until(() => document.querySelector(".o_sale_service_order .o-mail-Form-chatter"), "chatter");
            if (document.querySelector(".o-mail-Form-chatter.o-aside")) {
                throw new Error("the chatter must be below the form");
            }
            const cog = document.querySelector(".o_cp_action_menus button");
            if (cog) {
                cog.click();
                await until(() => document.querySelector(".o-dropdown--menu"), "gear menu");
                if (byText(".o-dropdown--menu", "Upload")) {
                    throw new Error("upload of quotations offered");
                }
            }
            byText(".o_notebook .nav-link", "Periods").click();
            await until(() => document.querySelector("[name=service_period_ids] .o_data_row"), "periods");
        """, ready="!!document.querySelector('.o_form_view')", login="so_screen")
