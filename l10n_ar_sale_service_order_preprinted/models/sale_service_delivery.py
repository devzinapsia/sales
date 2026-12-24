import textwrap

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Layout of the A4 pre-printed form (measured on Lara's real form): 12 ruled description
# lines, about 68 characters each at the printed font size.
PREPRINTED_LINES_PER_SHEET = 12
PREPRINTED_CHARS_PER_LINE = 68


class SaleServiceDelivery(models.Model):
    _inherit = "sale.service.delivery"

    l10n_ar_picking_type_id = fields.Many2one(
        "stock.picking.type",
        string="Delivery book",
        check_company=True,
        domain="[('l10n_ar_document_type_id', '!=', False), "
        "('l10n_ar_voucher_print_mode', '=', 'preprinted'), ('company_id', '=', company_id)]",
        default=lambda self: self.env.company.service_delivery_picking_type_id,
        help="Pre-printed delivery book (operation type with delivery guide) whose sequence "
        "proposes the number. The same book as the supplies deliveries.",
    )

    l10n_ar_sheet_count = fields.Integer(
        string="Sheets to print",
        compute="_compute_l10n_ar_sheet_count",
        help="Sheets of the pre-printed book this delivery takes: one number per sheet. "
        "Check you have them in your book before printing.",
    )

    # === COMPUTE METHODS === #

    @api.depends("description", "l10n_ar_picking_type_id")
    def _compute_l10n_ar_sheet_count(self):
        for delivery in self:
            delivery.l10n_ar_sheet_count = (
                len(delivery._get_preprinted_pages()) if delivery.l10n_ar_picking_type_id else 0
            )

    # === CONSTRAINT METHODS === #

    @api.constrains("name", "l10n_ar_picking_type_id", "description")
    def _check_l10n_ar_delivery_numbers(self):
        """The book is shared with the transfers of every warehouse and its sheets are
        handed out among employees: a number can't be used twice, on any of them."""
        for delivery in self.filtered(lambda d: d.name and d.l10n_ar_picking_type_id):
            book = delivery.l10n_ar_picking_type_id
            numbers = book._l10n_ar_split_delivery_numbers(delivery.name)
            if delivery.state != "cancel" and book.l10n_ar_voucher_print_mode == "preprinted":
                book._l10n_ar_check_sheet_count(numbers, delivery.l10n_ar_sheet_count)
            book._l10n_ar_check_delivery_numbers(numbers, deliveries=delivery)

    # === ONCHANGE METHODS === #

    @api.onchange("name", "description")
    def _onchange_l10n_ar_delivery_numbers(self):
        """Complete the first number typed with the next sheets and warn when the delivery
        takes several sheets, so the employee checks they have them."""
        book = self.l10n_ar_picking_type_id
        if not (self.name and book.l10n_ar_voucher_print_mode == "preprinted"):
            return
        numbers = self._l10n_ar_complete_numbers(self.name, self.description, book)
        name = ", ".join(numbers)
        if name != self.name:
            self.name = name
        warning = book._l10n_ar_sheets_warning(numbers)
        return {"warning": warning} if warning else None

    # === CRUD METHODS === #

    @api.model
    def _l10n_ar_complete_numbers(self, name, description, book):
        """Numbers of the delivery: completed with the point of sale and zeros, and, when
        only the first sheet is typed (or the numbers follow each other, e.g. completed
        before the text changed), one per sheet of the text."""
        numbers = book._l10n_ar_normalize_delivery_numbers(name)
        sheets = len(self._get_preprinted_pages_of(description))
        if len(numbers) != sheets and book._l10n_ar_is_consecutive_run(numbers):
            numbers = book._l10n_ar_expand_delivery_numbers(numbers[:1], sheets)
        return numbers

    def _l10n_ar_number_vals(self, vals, book):
        """Complete the number when it is typed, or when the text changes the sheets of a
        delivery not printed yet."""
        if not book or book.l10n_ar_voucher_print_mode != "preprinted":
            return vals
        name = vals["name"] if "name" in vals else (not self.printed and self.name)
        if not name:
            return vals
        description = vals["description"] if "description" in vals else self.description
        completed = ", ".join(self._l10n_ar_complete_numbers(name, description, book))
        if "name" in vals or completed != self.name:
            vals = dict(vals, name=completed)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        PickingType = self.env["stock.picking.type"]
        new_vals_list = []
        for vals in vals_list:
            book = PickingType.browse(vals["l10n_ar_picking_type_id"]) if vals.get(
                "l10n_ar_picking_type_id"
            ) else self.env.company.service_delivery_picking_type_id
            new_vals_list.append(self.browse()._l10n_ar_number_vals(vals, book))
        return super().create(new_vals_list)

    def write(self, vals):
        if not ({"name", "description", "l10n_ar_picking_type_id"} & set(vals)) or (
            "name" in vals and not vals["name"]
        ):
            return super().write(vals)
        PickingType = self.env["stock.picking.type"]
        for delivery in self:
            book = PickingType.browse(vals["l10n_ar_picking_type_id"]) if vals.get(
                "l10n_ar_picking_type_id"
            ) else delivery.l10n_ar_picking_type_id
            super(SaleServiceDelivery, delivery).write(delivery._l10n_ar_number_vals(vals, book))
        return True

    # === BUSINESS METHODS === #

    def _get_preprinted_pages(self):
        """Description lines of the delivery split in sheets of the pre-printed form. Each
        sheet burns one pre-printed number, so the count drives the numbering."""
        self.ensure_one()
        return self._get_preprinted_pages_of(self.description)

    @api.model
    def _get_preprinted_pages_of(self, description):
        lines = []
        for paragraph in (description or "").splitlines():
            wrapped = textwrap.wrap(paragraph, PREPRINTED_CHARS_PER_LINE) or [""]
            lines.extend(wrapped)
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            return [[]]
        return [
            lines[index:index + PREPRINTED_LINES_PER_SHEET]
            for index in range(0, len(lines), PREPRINTED_LINES_PER_SHEET)
        ]

    def _get_next_number(self):
        """Propose the numbers from the delivery book: one per printed sheet, comma
        separated, like l10n_ar_stock_preprinted does for supplies deliveries. CAI, its
        expiration and range aren't checked: they are printed on the paper."""
        self.ensure_one()
        picking_type = self.l10n_ar_picking_type_id
        if not picking_type:
            return super()._get_next_number()
        if picking_type.l10n_ar_voucher_print_mode != "preprinted":
            raise UserError(
                _("The delivery book %s isn't pre-printed.", picking_type.display_name)
            )
        sheets = len(self._get_preprinted_pages())
        return ", ".join(picking_type._l10n_ar_next_free_delivery_numbers(sheets))

    def _get_print_action(self):
        books = self.l10n_ar_picking_type_id
        if not books:
            return super()._get_print_action()
        if len(books) > 1 or len(self.filtered("l10n_ar_picking_type_id")) != len(self):
            raise UserError(_("Print together only service deliveries of the same delivery book."))
        report = books.service_delivery_report_id or self.env.ref(
            "l10n_ar_sale_service_order_preprinted.action_report_service_delivery_preprinted_a4"
        )
        # sudo: flagging the delivery as printed is a side effect of printing (see core)
        self.sudo().printed = True
        return report.report_action(self)

    @api.model
    def _preprinted_iva_box(self, partner):
        """Which box of the form gets the X: Responsable inscripto, Exento or No responsable
        (any other responsibility, e.g. final consumer or monotributo)."""
        code = partner.commercial_partner_id.l10n_ar_afip_responsibility_type_id.code
        if code == "1":
            return "ri"
        if code == "4":
            return "exempt"
        return "not_responsible"
