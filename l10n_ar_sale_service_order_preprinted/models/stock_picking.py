from odoo import api, fields, models

DELIVERY_NUMBER_HELP = (
    "Type the number of the delivery to print, checking it against the pre-printed book"
)


class StockPicking(models.Model):
    """Supplies deliveries print on the same pre-printed book as service deliveries, and its
    sheets are handed out among employees, so the number can be typed by hand: when typed
    it is used, otherwise the book proposes the next free one."""

    _inherit = "stock.picking"

    l10n_ar_delivery_guide_number = fields.Char(help=DELIVERY_NUMBER_HELP)

    # === CONSTRAINT METHODS === #

    @api.constrains("l10n_ar_delivery_guide_number", "picking_type_id")
    def _check_l10n_ar_delivery_numbers(self):
        for picking in self.filtered(
            lambda p: p.l10n_ar_delivery_guide_number
            and p.picking_type_id.l10n_ar_voucher_print_mode == "preprinted"
        ):
            book = picking.picking_type_id
            numbers = book._l10n_ar_split_delivery_numbers(picking.l10n_ar_delivery_guide_number)
            if (
                len(numbers) > 1
                and not self.env.context.get("l10n_ar_sheets_counted")
                and picking.state != "cancel"
            ):
                # Several numbers typed by hand: as many as printed sheets (a single one is
                # completed with the next sheets when written)
                book._l10n_ar_check_sheet_count(numbers, picking._l10n_ar_count_preprinted_sheets())
            book._l10n_ar_check_delivery_numbers(numbers, pickings=picking)

    # === CRUD METHODS === #

    def _l10n_ar_normalize_number_vals(self, vals, book):
        if (
            vals.get("l10n_ar_delivery_guide_number")
            and book.l10n_ar_voucher_print_mode == "preprinted"
            and book.l10n_ar_document_type_id
        ):
            numbers = book._l10n_ar_normalize_delivery_numbers(vals["l10n_ar_delivery_guide_number"])
            vals = dict(vals, l10n_ar_delivery_guide_number=",".join(numbers))
            if "l10n_ar_cai_data" not in vals and not (self and self.l10n_ar_cai_data):
                # A number typed by hand gets the same fiscal data as a proposed one
                vals["l10n_ar_cai_data"] = self._l10n_ar_preprinted_cai_data(book)
        return vals

    @api.model
    def _l10n_ar_preprinted_cai_data(self, book):
        """Same shape of the fiscal data as l10n_ar_stock_preprinted: the CAI is on the
        paper, but the reports read these keys."""
        return {
            "document_type_id": book.l10n_ar_document_type_id.id,
            "cai_authorization_code": False,
            "cai_expiration_date": False,
            "sequence_number_start": False,
            "sequence_number_end": False,
        }

    @api.onchange("l10n_ar_delivery_guide_number")
    def _format_document_number(self):
        """On pre-printed books complete the typed number with the point of sale and the
        zeros of the book ("150" is enough); l10n_ar_stock_ux requires the dash."""
        book = self.picking_type_id
        if (
            self.l10n_ar_delivery_guide_number
            and book.l10n_ar_voucher_print_mode == "preprinted"
            and book.l10n_ar_document_type_id
        ):
            numbers = book._l10n_ar_normalize_delivery_numbers(self.l10n_ar_delivery_guide_number)
            if len(numbers) == 1 and self._origin:
                # Counting the sheets renders the saved transfer
                numbers = book._l10n_ar_expand_delivery_numbers(
                    numbers, self._origin._l10n_ar_count_preprinted_sheets()
                )
            self.l10n_ar_delivery_guide_number = ",".join(numbers)
            warning = book._l10n_ar_sheets_warning(numbers)
            return {"warning": warning} if warning else None
        return super()._format_document_number()

    @api.model_create_multi
    def create(self, vals_list):
        PickingType = self.env["stock.picking.type"]
        vals_list = [
            self._l10n_ar_normalize_number_vals(vals, PickingType.browse(vals.get("picking_type_id")))
            for vals in vals_list
        ]
        pickings = super().create(vals_list)
        # A single number typed on a transfer of several sheets: complete the next ones
        for picking in pickings.filtered(
            lambda p: p.l10n_ar_delivery_guide_number
            and "," not in p.l10n_ar_delivery_guide_number
            and p.picking_type_id.l10n_ar_voucher_print_mode == "preprinted"
            and p.picking_type_id.l10n_ar_document_type_id
        ):
            picking.write({"l10n_ar_delivery_guide_number": picking.l10n_ar_delivery_guide_number})
        return pickings

    def write(self, vals):
        if not vals.get("l10n_ar_delivery_guide_number"):
            return super().write(vals)
        PickingType = self.env["stock.picking.type"]
        for picking in self:
            book = PickingType.browse(vals["picking_type_id"]) if vals.get(
                "picking_type_id"
            ) else picking.picking_type_id
            picking_vals = picking._l10n_ar_normalize_number_vals(vals, book)
            numbers = book._l10n_ar_split_delivery_numbers(
                picking_vals["l10n_ar_delivery_guide_number"]
            )
            if (
                len(numbers) == 1
                and book.l10n_ar_voucher_print_mode == "preprinted"
                and book.l10n_ar_document_type_id
                and not self.env.context.get("l10n_ar_sheets_counted")
            ):
                # Only the first sheet typed: the next sheets of the book follow it
                numbers = book._l10n_ar_expand_delivery_numbers(
                    numbers, picking._l10n_ar_count_preprinted_sheets()
                )
                picking_vals["l10n_ar_delivery_guide_number"] = ",".join(numbers)
                picking = picking.with_context(l10n_ar_sheets_counted=True)
            super(StockPicking, picking).write(picking_vals)
        return True

    # === BUSINESS METHODS === #

    def l10n_ar_action_create_delivery_guide(self):
        """On pre-printed books, take the next free numbers of the book (skipping the ones
        typed by hand on other documents) before l10n_ar_stock_preprinted numbers it: it
        keeps a number already set and only prints."""
        self.ensure_one()
        book = self.picking_type_id
        if book.l10n_ar_voucher_print_mode == "preprinted" and not self.l10n_ar_delivery_guide_number:
            # l10n_ar_stock_ux: clear error when the book has no prefix, before numbering
            self._l10n_ar_check_delivery_guide_prefix()
            sheets = self._l10n_ar_count_preprinted_sheets()
            # the sheets were just counted to take the numbers: don't render them again
            self.with_context(l10n_ar_sheets_counted=True).write({
                "l10n_ar_delivery_guide_number": ",".join(
                    book._l10n_ar_next_free_delivery_numbers(sheets)
                ),
                "l10n_ar_cai_data": self._l10n_ar_preprinted_cai_data(book),
            })
        return super().l10n_ar_action_create_delivery_guide()
