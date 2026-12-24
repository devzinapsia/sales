#. Generate and review the service delivery as usual.
#. Type the number of the first sheet you will print on, checking it against the
   pre-printed book (``150`` is enough: the point of sale and the zeros are completed). When
   the delivery takes several sheets, the next numbers follow it (150, 151...) and a warning
   asks to check you have all of them. Leave it empty and **Issue** takes the next free
   numbers of the delivery book.
#. **Print** on the pre-printed form. It can be printed again without changing the number.
#. If a form is torn or wasted, **Cancel** the delivery: its number stays registered.

The pre-printed book is shared by service deliveries and supplies transfers, and its sheets
are handed out among employees:

* The delivery guide number of transfers can also be typed by hand; when empty,
  **Generate delivery guide** takes the next free numbers of the book.
* A number can't be used twice in the book, on a transfer or a service delivery (cancelled
  ones included: their sheet was used).
* The numbers proposed by the book skip the ones already typed by hand.
* A delivery takes as many numbers as printed sheets. The service delivery shows its
  **Sheets to print**. Typing only the first number completes the next sheets, with a
  warning when there are several; numbers typed one by one (comma separated, e.g. not
  consecutive) must be as many as the sheets.
