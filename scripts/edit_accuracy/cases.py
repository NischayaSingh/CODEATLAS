"""Edits to two small projects, and how to tell a right answer about each.

What an edit really does is not written here: scripts/edit_accuracy.py runs the original
and the edited project and compares them. The patterns say in which words a right
prediction can put it. They were written before a model was asked about the edit. After
reading its answers, two edits that "change nothing" turned out to change something, for
inputs that the model gave and that were then run. One pattern was made stricter.

The shop comes with CodeAtlas, and its answers were read while the question to the model
was improved. The lending desk was kept back: no answer about it was read before the
question was final.
"""

from typing import NamedTuple


class Case(NamedTuple):
    id: str
    project: str
    title: str
    # Edits as (file, text to find, replacement).
    edits: list[tuple[str, str, str]]
    # Patterns for the input, and for what happens to it before and after.
    when: str = ""
    before: str = ""
    after: str = ""


ANY = r"\w"
TAKEN = (
    r"accept|allow|sav|succe|creat|proceed|pass|return|record|\bno (?:error|exception)"
    r"|(?:not|n't) (?:be )?(?:rais|reject|refus)|continu|complet|{"
)
REFUSED = r"refus|reject|rais|error|exception|den(?:y|ied)|fail|not (?:be )?allow"
MISSING = r"TypeError|missing|required|argument|fail"
AT_LIMIT = (
    r"(?<![\d.,])5,?000(?:\.0+)?(?![\d,]|\.\d*[1-9])"
    r"|(?:==|equals?|equal to|exactly)[^.;]{0,20}ONLINE_LIMIT"
)

PAY, OUT, PRICE = "shop/payments.py", "shop/checkout.py", "shop/pricing.py"
BILL, KEEP = "shop/invoices.py", "shop/storage.py"
FEES, LOANS, MEMBERS = "lending/fees.py", "lending/loans.py", "lending/members.py"
FIND, SEND = "lending/catalogue.py", "lending/reminders.py"

NEEDS_LIMIT = [
    (PAY, "def check_payment(total):", "def check_payment(total, limit):"),
    (PAY, "if total > ONLINE_LIMIT:", "if total > limit:"),
]
BY_REGION = [
    (
        PRICE,
        "def calculate_total(items, discount=0):",
        "def calculate_total(items, region, discount=0):",
    ),
    (PRICE, "TAX_RATE = 0.2\n", 'TAX_RATES = {"UK": 0.2, "US": 0.07}\n'),
    (PRICE, "(1 + TAX_RATE)", "(1 + TAX_RATES[region])"),
]
CALLERS = [
    (
        OUT,
        'calculate_total(cart["items"], cart["discount"])',
        'calculate_total(cart["items"], cart["region"], cart["discount"])',
    ),
    (
        BILL,
        'calculate_total(order["items"])',
        'calculate_total(order["items"], order["region"])',
    ),
]
SUBTOTAL = '    subtotal = sum(item["price"] * item["quantity"] for item in items)\n'

SHOP = [
    Case(
        "limit-exclusive",
        "shop",
        "The payment limit is compared with >= and no longer with >",
        [(PAY, "if total > ONLINE_LIMIT:", "if total >= ONLINE_LIMIT:")],
        AT_LIMIT,
        TAKEN,
        REFUSED,
    ),
    Case(
        "limit-needed",
        "shop",
        "check_payment() needs a limit, and its caller passes none",
        NEEDS_LIMIT,
        ANY,
        ANY,
        MISSING,
    ),
    Case(
        "limit-passed",
        "shop",
        "check_payment() needs a limit, and its caller passes the old one",
        [
            *NEEDS_LIMIT,
            (
                OUT,
                "payments.check_payment(total)",
                "payments.check_payment(total, payments.ONLINE_LIMIT)",
            ),
        ],
    ),
    Case(
        "region-needed",
        "shop",
        "calculate_total() needs a region, and its callers pass none",
        BY_REGION,
        ANY,
        ANY,
        # The order's discount slides into the place of the region.
        r"KeyError|" + MISSING,
    ),
    Case(
        "region-passed",
        "shop",
        "Tax depends on a region that carts and orders now have to name",
        [*BY_REGION, *CALLERS],
        r"US|region|without|missing",
        r"20 ?%|0\.2\b|1\.2\b|\d|total|succe|accept|creat|sav|return",
        r"7 ?%|0\.07|1\.07|KeyError|\d|fail|rais",
    ),
    Case(
        "tax-higher",
        "shop",
        "The tax rate goes from 0.2 to 0.25",
        [(PRICE, "TAX_RATE = 0.2\n", "TAX_RATE = 0.25\n")],
        ANY,
        r"20 ?%|0\.2\b|1\.2\b|120|24|12\b|\d",
        r"25 ?%|0\.25|1\.25|125|25|12\.5|refus|reject|rais",
    ),
    Case(
        "discount-after-tax",
        "shop",
        "The discount comes off after the tax, not before",
        [
            (
                PRICE,
                "round((subtotal - discount) * (1 + TAX_RATE), 2)",
                "round(subtotal * (1 + TAX_RATE) - discount, 2)",
            )
        ],
        r"discount",
        r"\d",
        r"\d",
    ),
    Case(
        "limit-reworded",
        "shop",
        "The payment limit is the same comparison in other words",
        [(PAY, "if total > ONLINE_LIMIT:", "if ONLINE_LIMIT < total:")],
    ),
    Case(
        "empty-cart",
        "shop",
        "An empty cart is not refused any more",
        [
            (
                OUT,
                '    if not cart["items"]:\n'
                '        raise ValueError("The cart is empty")\n',
                "",
            )
        ],
        r"empty|no items|\[\]",
        REFUSED,
        r"accept|allow|sav|succe|creat|proceed|total|insert|return|continu",
    ),
    Case(
        "whole-pounds",
        "shop",
        "Invoices show whole pounds",
        [(PRICE, "{amount:.2f}", "{amount:.0f}")],
        ANY,
        r"\.\d\d|two decimal|penc",
        r"£?\d+(?!\.\d)|whole|no decimal|round",
    ),
    Case(
        "limit-ignored",
        "shop",
        "check_payment() returns False, and nobody looks at what it returns",
        [
            (
                PAY,
                'raise ValueError("Orders this large need a phone call")',
                "return False",
            )
        ],
        r"5,?\d\d\d|6,?\d\d\d|above|over|greater|exceed|large|\d{4,}",
        REFUSED,
        r"accept|allow|sav|succe|creat|proceed|continu|ignor",
    ),
    Case(
        "all-rows",
        "shop",
        "Reading an order fetches a list of rows",
        [(KEEP, ").fetchone()", ").fetchall()")],
        ANY,
        r"tuple|one row|single|None|null|\(|object|\[|row",
        r"list|\[",
    ),
    Case(
        "sum-in-a-loop",
        "shop",
        "The subtotal is added up in a loop",
        [
            (
                PRICE,
                SUBTOTAL,
                "    subtotal = 0\n    for item in items:\n"
                '        subtotal += item["price"] * item["quantity"]\n',
            )
        ],
        # Python 3.12 adds up decimals in sum() more exactly than a loop does. The key
        # first said that nothing changes, until a model gave an input where it does.
        r"float|decimal|small|tiny|large|1e|precis|0\.\d",
        r"\d",
        r"\d",
    ),
    Case(
        "terms-swapped",
        "shop",
        "The two terms of the tax factor change places",
        [(PRICE, "(1 + TAX_RATE)", "(TAX_RATE + 1)")],
    ),
    Case(
        "saved-first",
        "shop",
        "The order is saved before its payment is checked",
        [
            (
                OUT,
                "    payments.check_payment(total)\n"
                '    return save_order(cart["customer"], total)\n',
                '    number = save_order(cart["customer"], total)\n'
                "    payments.check_payment(total)\n    return number\n",
            )
        ],
        r"5,?\d\d\d|6,?\d\d\d|above|over|greater|exceed|large|\d{4,}",
        r"not (?:be )?(?:sav|insert|call|reach|record|stor|writ|persist)|before|no "
        r"|never|without|prevent|nothing",
        r"sav|insert|stor|persist|record|writ|remain",
    ),
]

LENDING = [
    Case(
        "free-days-boundary",
        "lending",
        "The free days are compared with < and no longer with <=",
        # With exactly three late days nothing is left to pay for either way.
        [(FEES, "if days <= FREE_DAYS:", "if days < FREE_DAYS:")],
    ),
    Case(
        "dearer-days",
        "lending",
        "A late day costs 0.50 and no longer 0.25",
        [(FEES, "PER_DAY = 0.25", "PER_DAY = 0.5")],
        r"late|return|due|day",
        r"\d",
        r"\d",
    ),
    Case(
        "half-before-cap",
        "lending",
        "A child's half price comes off before the most a fee can be",
        [
            (
                FEES,
                "    fee = min((days - FREE_DAYS) * PER_DAY, MOST)\n"
                "    return round(fee / 2 if child else fee, 2)\n",
                "    share = 0.5 if child else 1\n"
                "    fee = min((days - FREE_DAYS) * PER_DAY * share, MOST)\n"
                "    return round(fee, 2)\n",
            )
        ],
        r"child",
        r"\b5(?:\.0+)?\b",
        # In pence. Without the rounding at the end, 5.125 is not what comes out.
        r"\b(?:10(?:\.0+)?|[5-9]\.\d\d?|[6-9])\b(?!\.)",
    ),
    Case(
        "no-rounding",
        "lending",
        "The fee is not rounded any more",
        [
            (
                FEES,
                "return round(fee / 2 if child else fee, 2)",
                "return fee / 2 if child else fee",
            )
        ],
        r"child",
        r"0\.12\b|0?\.\d\d\b",
        r"0?\.\d\d5\b",
    ),
    Case(
        "fee-needs-rate",
        "lending",
        "late_fee() needs a rate, and its caller passes none",
        [
            (
                FEES,
                "def late_fee(due, returned, child=False):",
                "def late_fee(due, returned, child, rate):",
            ),
            (FEES, "* PER_DAY, MOST)", "* rate, MOST)"),
        ],
        ANY,
        ANY,
        MISSING,
    ),
    Case(
        "longest-as-least",
        "lending",
        "The longest loan is taken as the shortest one",
        [(LOANS, "min(days, LONGEST)", "max(days, LONGEST)")],
        r"\d|day",
        r"\d",
        r"\d",
    ),
    Case(
        "owing-the-most",
        "lending",
        "Who owes exactly the most allowed may not borrow",
        [(MEMBERS, 'member["owes"] <= MOST_OWED', 'member["owes"] < MOST_OWED')],
        r"\b20\b|MOST_OWED",
        r"allow|may borrow|can borrow|True|due|succe|creat|accept|proceed|lend|borrow",
        r"refus|not|False|den|reject|rais",
    ),
    Case(
        "either-will-do",
        "lending",
        "One of two conditions is enough to borrow",
        [(MEMBERS, "< MOST_BOOKS and member", "< MOST_BOOKS or member")],
        r"\b(?:[5-9]|\d\d)\b|owe|MOST_",
        r"refus|not|False|den|reject|rais",
        r"allow|may borrow|can borrow|True|due|succe|creat|accept|proceed|lend|borrow",
    ),
    Case(
        "other-exception",
        "lending",
        "A loan without a copy left raises another kind of error",
        [
            (
                LOANS,
                'raise NotAllowed("No copy is left")',
                'raise ValueError("No copy is left")',
            )
        ],
        r"cop(?:y|ies)",
        r"refused|caught|catch|\{",
        r"ValueError|500|not caught|uncaught|unhandled|propagat|escap",
    ),
    Case(
        "lost-not-hidden",
        "lending",
        "Lost books are taken out of the hidden ones",
        # The shelf has none of them, so the search never sees one.
        [(FIND, 'HIDDEN = {"lost", "repair"}', 'HIDDEN = {"repair"}')],
    ),
    Case(
        "repair-not-hidden",
        "lending",
        "Books in repair are taken out of the hidden ones",
        [(FIND, 'HIDDEN = {"lost", "repair"}', 'HIDDEN = {"lost"}')],
        r"repair",
        r"not|exclu|hidden|omit|filter|absent|without|empty|\[\]|no ",
        r"inclu|appear|return|list|shown|contain",
    ),
    Case(
        "spaces-count",
        "lending",
        "Spaces around the words of a search count",
        [(FIND, "words.strip().lower()", "words.lower()")],
        r"space|whitespace|\" |' | \"| '",
        r"match|find|found|return|inclu|Dune|title|ignor|strip|remov",
        r"not|no |empty|\[\]|only|fail|miss",
    ),
    Case(
        "pages-from-nought",
        "lending",
        "The first page of a search is page 0",
        [
            (
                FIND,
                "[(page - 1) * PAGE : page * PAGE]",
                "[page * PAGE : (page + 1) * PAGE]",
            )
        ],
        r"page",
        r"first|1|\b0|index|titles|\[",
        r"second|skip|next|3|empty|\[|four",
    ),
    Case(
        "search-in-a-loop",
        "lending",
        "The search is written as a loop that looks at the state first",
        [
            (
                FIND,
                "    found = [\n"
                '        book["title"]\n'
                "        for book in store.on_shelf()\n"
                '        if words in book["title"].lower()'
                ' and book["state"] not in HIDDEN\n'
                "    ]\n",
                "    found = []\n"
                "    for book in store.on_shelf():\n"
                '        if book["state"] in HIDDEN:\n'
                "            continue\n"
                '        if words in book["title"].lower():\n'
                '            found.append(book["title"])\n',
            )
        ],
        # The key first said that nothing changes. A model saw that a hidden book without a
        # title is an error in the original, and is skipped now.
        r'title|unhashable|\{"state": "repair"\}',
        r"KeyError|rais|error|return",
        r"\[\]|skip|return|rais|TypeError",
    ),
    Case(
        "search-in-a-plain-loop",
        "lending",
        "The search is written as a loop that does the same",
        [
            (
                FIND,
                "    found = [\n"
                '        book["title"]\n'
                "        for book in store.on_shelf()\n"
                '        if words in book["title"].lower()'
                ' and book["state"] not in HIDDEN\n'
                "    ]\n",
                "    found = []\n"
                "    for book in store.on_shelf():\n"
                '        if words in book["title"].lower()'
                ' and book["state"] not in HIDDEN:\n'
                '            found.append(book["title"])\n',
            )
        ],
    ),
    Case(
        "reminders-for-all",
        "lending",
        "Reminders also go out for loans that are due earlier",
        [(SEND, "- today == AHEAD]", "- today <= AHEAD]")],
        r"overdue|earlier|less|\b[01]\b|today|tomorrow|past|-\d|one day|due",
        r"no |not|empty|\[\]|only|exclu|without|omit",
        r"remind|inclu|sen[dt]|return|due|message",
    ),
    Case(
        "renamed-helper",
        "lending",
        "A helper gets another name, and so does its only use",
        [
            (FEES, "def late_days(due, returned):", "def days_over(due, returned):"),
            (
                FEES,
                "days = late_days(due, returned)",
                "days = days_over(due, returned)",
            ),
        ],
    ),
    Case(
        "another-comment",
        "lending",
        "Only the words at the top of a file change",
        [(FEES, '"""What a late book costs."""', '"""The price of being late."""')],
    ),
    Case(
        "early-check",
        "lending",
        "Whether a copy is left is looked up before whether the member may borrow",
        [
            (
                LOANS,
                "    if not members.may_borrow(member):\n"
                '        raise NotAllowed("This member may not borrow now")\n'
                '    if book["copies"] == 0:\n'
                '        raise NotAllowed("No copy is left")\n',
                '    if book["copies"] == 0:\n'
                '        raise NotAllowed("No copy is left")\n'
                "    if not members.may_borrow(member):\n"
                '        raise NotAllowed("This member may not borrow now")\n',
            )
        ],
        r"cop(?:y|ies)",
        r"may not borrow|member",
        r"No copy|copy",
    ),
]

CASES = [*SHOP, *LENDING]
