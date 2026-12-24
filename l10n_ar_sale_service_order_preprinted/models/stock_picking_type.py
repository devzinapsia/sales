import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# A typed delivery guide number: optional point of sale, dash, number
DELIVERY_NUMBER_RE = re.compile(r"^(?:(\d{1,5})-)?(\d{1,8})$")
# Proposing the next free number skips at most this many numbers already used by hand
MAX_SKIPPED_NUMBERS = 1000

CALIBRATION_FIELDS = {
    "service_delivery_report_id",
    "service_print_margin_top_mm",
    "service_print_margin_left_mm",
}


class StockPickingType(models.Model):
    """The delivery book (talonario) of Argentinean delivery guides is the operation type:
    l10n_ar_stock keeps there the document type, the point of sale prefix and the number
    sequence, and l10n_ar_stock_preprinted the print mode. Service deliveries reuse the same
    operation type, so supplies and services consume the numbers of the same paper book."""

    _inherit = "stock.picking.type"

    service_delivery_report_id = fields.Many2one(
        "ir.actions.report",
        string="Service delivery print format",
        domain="[('model', '=', 'sale.service.delivery')]",
        default=lambda self: self.env.ref(
            "l10n_ar_sale_service_order_preprinted.action_report_service_delivery_preprinted_a4",
            raise_if_not_found=False,
        ),
        help="Layout used to print service deliveries on the pre-printed form of this "
        "delivery book. A new form is a new report, maintained by the developers.",
    )
    service_print_margin_top_mm = fields.Float(
        string="Top offset (mm)",
        help="Calibration of the printer: moves every printed field down (or up, negative).",
    )
    service_print_margin_left_mm = fields.Float(
        string="Left offset (mm)",
        help="Calibration of the printer: moves every printed field right (or left, negative).",
    )

    @api.constrains("service_print_margin_top_mm", "service_print_margin_left_mm")
    def _check_service_print_margins(self):
        for picking_type in self:
            if abs(picking_type.service_print_margin_top_mm) > 50 or abs(
                picking_type.service_print_margin_left_mm
            ) > 50:
                raise ValidationError(_("The print offsets must be between -50 and 50 mm."))

    def write(self, vals):
        if CALIBRATION_FIELDS & set(vals) and not self.env.su:
            self.env["sale.order"]._check_service_group("sale_service_order.group_service_order_book")
            if set(vals) <= CALIBRATION_FIELDS:
                # sudo: operation types are inventory administration; the delivery book
                # permission (8) allows changing only the print format and calibration,
                # checked just above, and nothing else of the operation type
                self.check_access("read")
                return super(StockPickingType, self.sudo()).write(vals)
        return super().write(vals)

    # === BUSINESS METHODS === #

    @api.model
    def _l10n_ar_split_delivery_numbers(self, numbers):
        """The numbers of a delivery: one per sheet, comma separated."""
        return [number for number in re.split(r"[,;\s]+", numbers or "") if number]

    def _l10n_ar_normalize_delivery_numbers(self, numbers):
        """Complete the numbers typed by hand with the point of sale of the delivery book
        and the zeros, so "150" becomes "0001-00000150", and check they belong to it.
        Returns the list of numbers."""
        self.ensure_one()
        point_of_sale = (self.l10n_ar_sequence_id.prefix or "").rstrip("-")
        result = []
        for number in self._l10n_ar_split_delivery_numbers(numbers):
            match = DELIVERY_NUMBER_RE.match(number)
            if not match:
                raise UserError(
                    _("%(number)s isn't a valid delivery guide number: type it as on the "
                      "pre-printed form, e.g. %(example)s.",
                      number=number, example="%s-00000150" % (point_of_sale or "0001"))
                )
            typed_pos, sequence_number = match.groups()
            if point_of_sale and typed_pos and typed_pos.zfill(len(point_of_sale)) != point_of_sale:
                raise UserError(
                    _("%(number)s doesn't belong to the delivery book %(book)s, whose point of "
                      "sale is %(pos)s.",
                      number=number, book=self.display_name, pos=point_of_sale)
                )
            pos = point_of_sale or (typed_pos.zfill(4) if typed_pos else "")
            result.append("%s-%s" % (pos, sequence_number.zfill(8)) if pos else sequence_number.zfill(8))
        return result

    def _l10n_ar_shared_books(self):
        """Operation types that share the paper book (the number sequence) of these ones,
        e.g. the deliveries of every warehouse printed on the same pre-printed book."""
        sequences = self.l10n_ar_sequence_id
        if not sequences:
            return self
        # sudo: the check spans every warehouse sharing the book, whatever the user sees
        return self.sudo().with_context(active_test=False).search(
            [("l10n_ar_sequence_id", "in", sequences.ids)]
        )

    def _l10n_ar_used_delivery_numbers(self, numbers, pickings=None, deliveries=None):
        """Numbers among ``numbers`` already used by a transfer or a service delivery of the
        same paper book, other than ``pickings`` / ``deliveries``. Cancelled ones count:
        their sheet was used. Returns {number: document}."""
        self.ensure_one()
        books = self._l10n_ar_shared_books()
        used = {}
        # sudo: numbers of the book are checked across warehouses and users
        Picking = self.env["stock.picking"].sudo().with_context(active_test=False)
        Delivery = self.env["sale.service.delivery"].sudo().with_context(active_test=False)
        for number in numbers:
            candidates = Picking.search([
                ("picking_type_id", "in", books.ids),
                ("l10n_ar_delivery_guide_number", "ilike", number),
                ("id", "not in", (pickings or Picking).ids),
            ])
            for picking in candidates:
                if number in self._l10n_ar_split_delivery_numbers(picking.l10n_ar_delivery_guide_number):
                    used[number] = picking.name
                    break
            if number in used:
                continue
            candidates = Delivery.search([
                ("l10n_ar_picking_type_id", "in", books.ids),
                ("name", "ilike", number),
                ("id", "not in", (deliveries or Delivery).ids),
            ])
            for delivery in candidates:
                if number in self._l10n_ar_split_delivery_numbers(delivery.name):
                    used[number] = delivery.display_name
                    break
        return used

    def _l10n_ar_check_delivery_numbers(self, numbers, pickings=None, deliveries=None):
        self.ensure_one()
        repeated = {number for number in numbers if numbers.count(number) > 1}
        if repeated:
            raise ValidationError(
                _("The number %s is repeated in the same delivery.", ", ".join(sorted(repeated)))
            )
        used = self._l10n_ar_used_delivery_numbers(numbers, pickings=pickings, deliveries=deliveries)
        if used:
            raise ValidationError(
                _("The delivery book %(book)s already used these numbers: %(used)s. Check the "
                  "number against the pre-printed form.",
                  book=self.display_name,
                  used=", ".join("%s (%s)" % item for item in sorted(used.items())))
            )

    @api.model
    def _l10n_ar_expand_delivery_numbers(self, numbers, sheets):
        """Only the number of the first sheet is typed: the next sheets of the book follow
        it (150 on 3 sheets → 150, 151, 152)."""
        if len(numbers) != 1 or sheets <= 1:
            return numbers
        pos, __, first = numbers[0].rpartition("-")
        width = len(first)
        return [
            "%s-%s" % (pos, str(int(first) + offset).zfill(width)) if pos
            else str(int(first) + offset).zfill(width)
            for offset in range(sheets)
        ]

    @api.model
    def _l10n_ar_is_consecutive_run(self, numbers):
        """Whether the numbers follow each other from the first one, as expanded above."""
        return numbers == self._l10n_ar_expand_delivery_numbers(numbers[:1], len(numbers))

    @api.model
    def _l10n_ar_sheets_warning(self, numbers):
        if len(numbers) <= 1:
            return False
        return {
            "title": _("Several sheets"),
            "message": _(
                "This delivery takes %(sheets)s sheets of the pre-printed book: %(numbers)s. "
                "Check you have all of them in your book before printing.",
                sheets=len(numbers), numbers=", ".join(numbers),
            ),
        }

    @api.model
    def _l10n_ar_check_sheet_count(self, numbers, sheets):
        """Each printed sheet burns one number of the paper: as many numbers as sheets.
        The sheets are handed out among employees, so Odoo can't know which ones each one
        has: telling how many sheets the print takes lets them check it."""
        if sheets and len(numbers) != sheets:
            raise ValidationError(
                _("This delivery takes %(sheets)s sheet(s) of the pre-printed book: type the "
                  "number of the first sheet only (the next ones follow it), or one number "
                  "per sheet separated by commas. Typed: %(typed)s.",
                  sheets=sheets, typed=", ".join(numbers))
            )

    def _l10n_ar_next_free_delivery_numbers(self, count):
        """Next ``count`` numbers of the book, skipping the ones already typed by hand on
        other documents: the sequence doesn't move when a number is typed."""
        self.ensure_one()
        # sudo: the sequence of the book belongs to inventory configuration; users issuing
        # deliveries only consume its next numbers
        book = self.sudo()
        book._ensure_l10n_ar_stock_sequence()
        sequence = book.l10n_ar_sequence_id
        numbers = []
        skipped = 0
        while len(numbers) < count:
            number = sequence.next_by_id()
            if self._l10n_ar_used_delivery_numbers([number]):
                skipped += 1
                if skipped > MAX_SKIPPED_NUMBERS:
                    raise UserError(
                        _("Too many numbers of the delivery book %s are already used: update "
                          "its next number.", self.display_name)
                    )
                continue
            numbers.append(number)
        return numbers
