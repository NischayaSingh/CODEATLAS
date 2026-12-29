"""Drafts that went wrong, and the code that a good repair ends with.

Each is an edit that somebody leaves half done, or finishes in one place only. The
accepted results are compared as parsed code, so layout and comments do not count. No
repair is ever run.

The drafts of the shop were tried while "Fix with AI" was built. Those of the lending
desk were kept back until it was finished, and what is accepted for them was written
before a model was asked.
"""

from typing import NamedTuple

PAY, OUT, PRICE = "shop/payments.py", "shop/checkout.py", "shop/pricing.py"
BILL = "shop/invoices.py"
FEES, LOANS, MEMBERS = "lending/fees.py", "lending/loans.py", "lending/members.py"
FIND = "lending/catalogue.py"


class Broken(NamedTuple):
    id: str
    project: str
    title: str
    # Edits of the original as (file, text to find, replacement).
    edits: list[tuple[str, str, str]]
    # What the project may be after the repair, each as edits of the original. An empty
    # list is the original itself.
    accepted: list[list[tuple[str, str, str]]]


HEAD = '''def calculate_total(items, discount=0):
    """The price of a cart, with tax."""
    subtotal = sum('''
NEW_NAME = (PRICE, "def format_price(amount)", "def show_price(amount)")
STRICT = (PAY, "if total > ONLINE_LIMIT:", "if total >= ONLINE_LIMIT:")
LIMIT = (PAY, "if total > ONLINE_LIMIT:", "if total > limit:")
DUE = (LOANS, "def due_day(today, days):", "def last_day(today, days):")
CHILD = (MEMBERS, 'return member["age"] < ADULT', 'return member["age"] < adult')

BROKEN = [
    Broken(
        "head-gone",
        "shop",
        "The first lines of a function are deleted, and the rest is left",
        [(PRICE, HEAD, "    sum(")],
        [[]],
    ),
    Broken(
        "bracket-open",
        "shop",
        "A closing bracket is lost",
        [(OUT, 'cart["discount"])', 'cart["discount"]')],
        [[]],
    ),
    Broken(
        "colon-lost",
        "shop",
        "A comparison is changed, and its colon is lost",
        [(PAY, "if total > ONLINE_LIMIT:", "if total >= ONLINE_LIMIT")],
        [[STRICT]],
    ),
    Broken(
        "half-a-parameter",
        "shop",
        "A new parameter is typed without its value",
        [(PRICE, "(items, discount=0):", "(items, region=, discount=0):")],
        [
            [],
            [(PRICE, "(items, discount=0):", "(items, discount=0, region=None):")],
            [(PRICE, "(items, discount=0):", '(items, discount=0, region=""):')],
        ],
    ),
    Broken(
        "renamed-once",
        "shop",
        "A function is renamed, and its caller is not",
        [NEW_NAME],
        [
            [
                NEW_NAME,
                (BILL, "calculate_total, format_price", "calculate_total, show_price"),
                (BILL, "{format_price(total)}", "{show_price(total)}"),
            ]
        ],
    ),
    Broken(
        "limit-asked",
        "shop",
        "A function asks for one more value, and its caller passes none",
        [LIMIT, (PAY, "check_payment(total):", "check_payment(total, limit):")],
        [
            [
                LIMIT,
                (
                    PAY,
                    "check_payment(total):",
                    "check_payment(total, limit=ONLINE_LIMIT):",
                ),
            ],
            [
                LIMIT,
                (PAY, "check_payment(total):", "check_payment(total, limit):"),
                (
                    OUT,
                    "check_payment(total)",
                    "check_payment(total, payments.ONLINE_LIMIT)",
                ),
            ],
        ],
    ),
    Broken(
        "line-gone",
        "shop",
        "The line that works out a value is deleted, and the value is still used",
        [
            (
                PRICE,
                '    subtotal = sum(item["price"] * item["quantity"] for item in items)\n',
                "",
            )
        ],
        [[]],
    ),
    Broken(
        "import-gone",
        "shop",
        "An import is deleted, and what it brought is still used",
        [(OUT, "from shop.storage import save_order\n", "")],
        [[]],
    ),
    Broken(
        "fee-head-gone",
        "lending",
        "The first lines of a function are deleted, and the rest is left",
        [
            (
                FEES,
                (
                    "def late_fee(due, returned, child=False):\n"
                    "    days = late_days(due, returned)\n"
                ),
                "",
            )
        ],
        [[]],
    ),
    Broken(
        "list-open",
        "lending",
        "The end of a list is deleted",
        [(FIND, "not in HIDDEN\n    ]\n", "not in HIDDEN\n")],
        [[]],
    ),
    Broken(
        "quote-lost",
        "lending",
        "A quote is lost",
        [(FIND, '{"lost", "repair"}', '{"lost, "repair"}')],
        [[]],
    ),
    Broken(
        "half-a-condition",
        "lending",
        "A condition is typed up to the word or",
        [(MEMBERS, 'if member["blocked"]:', 'if member["blocked"] or')],
        [[]],
    ),
    Broken(
        "day-renamed-once",
        "lending",
        "A function is renamed, and the call in the same file is not",
        [DUE],
        [[DUE, (LOANS, "due = due_day(today, days)", "due = last_day(today, days)")]],
    ),
    Broken(
        "constant-gone",
        "lending",
        "A constant is deleted, and a condition still uses it",
        [(MEMBERS, "MOST_OWED = 20\n", "")],
        [[]],
    ),
    Broken(
        "age-asked",
        "lending",
        "A function asks for one more value, and its caller passes none",
        [CHILD, (MEMBERS, "is_child(member):", "is_child(member, adult):")],
        [
            [CHILD, (MEMBERS, "is_child(member):", "is_child(member, adult=ADULT):")],
            [
                CHILD,
                (MEMBERS, "is_child(member):", "is_child(member, adult):"),
                (LOANS, "is_child(member)", "is_child(member, members.ADULT)"),
            ],
        ],
    ),
    Broken(
        "indent-lost",
        "lending",
        "A line loses its indentation",
        [
            (
                MEMBERS,
                '["blocked"]:\n        return False',
                '["blocked"]:\n    return False',
            )
        ],
        [[]],
    ),
]
