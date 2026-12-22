from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOdoo20(TransactionCase):

    def test_views_load(self):
        views = self.env["ir.ui.view"].browse(self.env["ir.model.data"].sudo().search([
            ("module", "=", "l10n_ar_sale_service_order_preprinted"), ("model", "=", "ir.ui.view"),
        ]).mapped("res_id"))
        self.assertTrue(views)
        for view in views.filtered("model"):
            root = view.inherit_id or view
            self.env[view.model].get_view(root.id, root.type)
