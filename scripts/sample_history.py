"""Write the histories that come with the samples, to backend/codeatlas/samples/history.

The four small samples were written for CodeAtlas and never had a history, so theirs is
an example: a few steps that end in the sample as it is. The samples from other people's
projects get the commits that the clone in demo/ has, and those are real. Run `make demo`
first. `git fetch --deepen` in a clone brings more of its commits here.
"""

import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath

from codeatlas.indexing.ingest import useful
from codeatlas.indexing.past import files
from codeatlas.indexing.samples import HERE
from demo_history import versions as banking
from demo_history import without

DEMO = Path(__file__).resolve().parents[1] / "demo"
EXAMPLE = (
    "This is an example history, written to show the view. The sample was not made "
    "in these steps."
)
REAL = (
    "This sample comes with {count} of the project, as published. Add the project with "
    "its GitHub link to step through more of its history."
)
# The folder of the clone a sample was packed from, and how many commits to keep.
PUBLISHED = {
    "sample-carddemo": ("carddemo", "app"),
    "sample-tutorial": ("flask", "examples/tutorial"),
    "sample-healthchecks": ("healthchecks", ""),
    "sample-django": ("django", "django"),
}
MOST = 10


def leave_out(now, *paths):
    return {path: text for path, text in now.items() if path not in paths}


def shop():
    now = files("sample-shop")
    checkout, pricing = "shop/checkout.py", "shop/pricing.py"
    orders, storage = "shop/api/orders.py", "shop/storage.py"
    # Going back, one step at a time.
    invoices = leave_out(
        now,
        "shop/catalogue.py",
        "shop/search.py",
        "shop/newsletter.py",
        "tests/test_newsletter.py",
    )
    limit = without(
        without(
            leave_out(invoices, "shop/invoices.py"),
            orders,
            ("from shop.invoices import invoice_text\n", ""),
            (
                (
                    '\n\n@app.post("/invoices")\ndef create_invoice(order: dict):\n'
                    '    return {"text": invoice_text(order)}\n'
                ),
                "",
            ),
        ),
        pricing,
        ('\n\ndef format_price(amount):\n    return f"£{amount:.2f}"\n', ""),
    )
    discount = without(
        leave_out(limit, "shop/payments.py"),
        checkout,
        ("from shop import payments\n", ""),
        ("    payments.check_payment(total)\n", ""),
    )
    discount = without(
        discount,
        "tests/test_checkout.py",
        (
            (
                "\n\ndef test_a_large_order_is_refused():\n"
                '    items = [{"price": 6000, "quantity": 1}]\n'
                '    with pytest.raises(ValueError, match="phone call"):\n'
                '        place_order({"items": items, "customer": "Ann", "discount": 0})\n'
            ),
            "",
        ),
    )
    lookup = without(
        without(
            without(
                discount,
                pricing,
                ("items, discount=0", "items"),
                ("(subtotal - discount)", "subtotal"),
            ),
            checkout,
            ('cart["items"], cart["discount"]', 'cart["items"]'),
        ),
        "tests/test_pricing.py",
        (
            (
                "\n\ndef test_discount_comes_off_before_tax():\n"
                '    assert calculate_total([{"price": 10, "quantity": 1}], 5) == 6\n'
            ),
            "",
        ),
    )
    lookup = without(lookup, "tests/test_checkout.py", (', "discount": 0', ""))
    first = without(
        without(
            lookup,
            orders,
            ("from shop.storage import find_order\n", ""),
            (
                (
                    '\n\n@app.get("/orders/{number}")\ndef read_order(number: int):\n'
                    "    return find_order(number)\n"
                ),
                "",
            ),
        ),
        storage,
        (
            (
                "\n\ndef find_order(number):\n    with connect() as conn:\n"
                "        return conn.execute(\n"
                '            "SELECT customer, total FROM ORDERS WHERE id = ?", (number,)\n'
                "        ).fetchone()\n"
            ),
            "",
        ),
    )
    return [
        ("2026-09-07T10:00:00", "Take orders for what is in the cart", first),
        ("2026-09-21T14:20:00", "Look an order up by its number", lookup),
        ("2026-10-06T11:45:00", "Take a discount off before the tax", discount),
        ("2026-10-27T16:05:00", "Send large orders to the phone", limit),
        ("2026-11-10T09:30:00", "Write an invoice for an order", invoices),
        ("2026-12-01T15:10:00", "Search the catalogue and mail subscribers", now),
    ]


def payments():
    now = files("sample-payments")
    service, routes = "services/payments.py", "api/routes.py"
    balance = leave_out(now, "trace_demo.py")
    checked = without(
        without(
            balance,
            routes,
            ("from data.ledger import balance\n", ""),
            (
                '\n\n@app.get("/balance")\ndef get_balance():\n    return balance()\n',
                "",
            ),
        ),
        "data/ledger.py",
        (
            (
                "\n\ndef balance():\n    with connect() as conn:\n        return "
                'conn.execute("SELECT SUM(amount) FROM TRANSACTIONS").fetchone()[0] or 0\n'
            ),
            "",
        ),
    )
    first = without(
        checked,
        service,
        (
            (
                "def validate(amount):\n    if amount <= 0:\n"
                '        raise ValueError("Amount must be positive")\n    return amount\n\n\n'
            ),
            "",
        ),
        ("record(validate(amount))", "record(amount)"),
    )
    return [
        ("2026-10-12T10:15:00", "Save a payment to the ledger", first),
        ("2026-10-26T13:40:00", "Refuse an amount that is not positive", checked),
        ("2026-11-09T11:05:00", "Show the balance", balance),
        ("2026-11-23T17:30:00", "Add a run that can be traced", now),
    ]


def payroll():
    now = files("sample-payroll")
    people, run, tax = "employee_io.f90", "payroll.f90", "tax_rules.f90"
    plain = without(
        now,
        people,
        ("    real :: overtime\n\n", "\n"),
        ("    overtime = max(person%hours - 160.0, 0.0)\n", ""),
        (" + overtime * person%rate * 0.5", ""),
    )
    flat = without(
        plain,
        tax,
        (
            (
                "    else if (taxable < 4000.0) then\n"
                "      income_tax = taxable * 0.20\n"
                "    else\n"
                "      income_tax = 800.0 + (taxable - 4000.0) * 0.40\n"
            ),
            "    else\n      income_tax = taxable * 0.20\n",
        ),
    )
    first = without(
        leave_out(flat, tax),
        run,
        ("  use tax_rules\n", ""),
        ("  real :: gross, tax, net, total\n", "  real :: gross, total\n"),
        ("    tax = income_tax(gross)\n    net = gross - tax\n", ""),
        ("total + net", "total + gross"),
        ("gross, tax, net)", "gross)"),
    )
    first = without(
        first,
        people,
        ("save_payslip(id, gross, tax, net)", "save_payslip(id, gross)"),
        (
            "    real, intent(in) :: gross, tax, net\n",
            "    real, intent(in) :: gross\n",
        ),
        ("'(I6,3F12.2)') id, gross, tax, net", "'(I6,F12.2)') id, gross"),
    )
    return [
        ("2026-08-31T09:00:00", "Pay everyone for their hours", first),
        ("2026-09-30T10:30:00", "Take income tax off at one rate", flat),
        ("2026-10-30T15:00:00", "Tax what is above 4,000 at 40 percent", plain),
        ("2026-11-30T09:45:00", "Pay overtime at time and a half", now),
    ]


def before(new, old):
    """The files that were different in the older version; None for one not there yet."""
    return {
        path: old.get(path)
        for path in sorted(new.keys() | old.keys())
        if new.get(path) != old.get(path)
    }


def example(key, steps):
    if steps[-1][2] != files(key):
        # Banking is told without its files that are not code.
        rest = {p: t for p, t in files(key).items() if p not in steps[-1][2]}
        steps = [(date, message, now | rest) for date, message, now in steps]
    assert steps[-1][2] == files(key), key
    found = []
    old = {}
    for date, message, now in steps:
        name = json.dumps([date, message, sorted(now.items())])
        found.append(
            {
                "sha": hashlib.sha1(name.encode()).hexdigest(),
                "date": date + "+00:00",
                "author": "CodeAtlas sample",
                "message": message,
                "before": before(now, old) if old else {},
            }
        )
        old = now
    return {"about": EXAMPLE, "commits": found}


def git(clone, *args):
    return subprocess.run(
        ["git", "-C", str(DEMO / clone), "-c", "core.quotepath=off", *args],
        capture_output=True,
        check=True,
    ).stdout


def published(key):
    clone, folder = PUBLISHED[key]
    place = [folder] if folder else ["."]
    # Without the first commit of a shallow clone, which seems to add every file.
    edge = set()
    shallow = DEMO / clone / ".git/shallow"
    if shallow.exists():
        edge = set(shallow.read_text().split())
    rows = [
        line.split("\t", 3)
        for line in git(clone, "log", "--format=%H%x09%aI%x09%an%x09%s", "--", *place)
        .decode()
        .splitlines()
    ]
    now = files(key)
    prefix = folder + "/" if folder else ""

    def text(sha, path):
        try:
            return git(clone, "show", f"{sha}:{prefix}{path}").decode()
        except (subprocess.CalledProcessError, UnicodeError):
            return None

    def read(path):
        # Only what CodeAtlas reads, as the sample itself has.
        return useful(path) and (
            path in now
            or PurePosixPath(path).suffix in {PurePosixPath(p).suffix for p in now}
        )

    found = []
    for sha, date, author, message in rows:
        if len(found) == MOST:
            break
        old = {}
        if sha in edge and not found:
            break
        if sha not in edge:
            changed = git(
                clone, "diff", "--name-only", "--no-renames", f"--relative={prefix}",
                f"{sha}~1", sha,
            ).decode().splitlines()  # fmt: skip
            old = {
                path: text(f"{sha}~1", path)
                for path in changed
                if read(path) and text(f"{sha}~1", path) != text(sha, path)
            }
            if not old:
                continue
        found.append(
            {"sha": sha, "date": date, "author": author, "message": message,
             "before": old}
        )  # fmt: skip
        if sha in edge:
            break
    if not found:
        sha, date, author, message = rows[0]
        found = [{"sha": sha, "date": date, "author": author, "message": message}]
    # The oldest has nothing before it here.
    found[-1]["before"] = {}
    address = git(clone, "remote", "get-url", "origin").decode().strip()
    count = "one version" if len(found) == 1 else f"the last {len(found)} versions"
    return {
        "about": REAL.format(count=count),
        "link": address.removesuffix(".git"),
        "commits": found[::-1],
    }


def main():
    made = {
        "sample-shop": lambda: example("sample-shop", shop()),
        "sample-payments": lambda: example("sample-payments", payments()),
        "sample-payroll": lambda: example("sample-payroll", payroll()),
        "sample-banking": lambda: example("sample-banking", banking()),
        **{key: lambda key=key: published(key) for key in PUBLISHED},
    }
    from codeatlas.indexing.samples import SAMPLES

    (HERE / "history").mkdir(exist_ok=True)
    for key, make in made.items():
        target = HERE / "history" / f"{SAMPLES[key].name}.json"
        found = make()
        target.write_text(
            json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"{target.name}: {len(found['commits'])} versions")


if __name__ == "__main__":
    main()
