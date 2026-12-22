from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestOdoo20(TransactionCase):

    def test_views_load(self):
        views = self.env["ir.ui.view"].browse(self.env["ir.model.data"].sudo().search([
            ("module", "=", "sales_base"), ("model", "=", "ir.ui.view"),
        ]).mapped("res_id"))
        self.assertTrue(views)
        for view in views.filtered("model"):
            root = view.inherit_id or view
            self.env[view.model].get_view(root.id, root.type)

    def test_access_rights(self):
        manager = new_test_user(self.env, "price_manager", groups="sales_team.group_sale_manager")
        salesman = new_test_user(self.env, "price_salesman", groups="sales_team.group_sale_salesman")
        for model in ("sales_base.pricelist.mass.update", "sales_base.pricelist.mass.update.line"):
            for operation in ("read", "write", "create", "unlink"):
                self.assertTrue(self.env[model].with_user(manager).has_access(operation))
                self.assertFalse(self.env[model].with_user(salesman).has_access(operation))
