"""Projects that come with CodeAtlas, to look around in before adding one's own.

They are kept as ZIP files of source code. scripts/samples.py makes them from demo/.
"""

import zipfile
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).parents[1] / "samples"


class Sample(NamedTuple):
    id: str
    name: str  # the project's name, and that of the folder it is read from
    title: str
    language: str
    about: str


SAMPLES = {
    s.id: s
    for s in (
        Sample(
            "sample-shop",
            "sample-shop",
            "Small shop",
            "Python",
            "Prices, taxes and checkout. The guided edits use this one.",
        ),
        Sample(
            "sample-carddemo",
            "carddemo",
            "CardDemo, a mainframe credit card system",
            "COBOL and JCL",
            "Screens, batch jobs and copybooks, published by AWS.",
        ),
        Sample(
            "sample-payroll",
            "fortran-payroll",
            "Payroll run",
            "FORTRAN",
            "Reads employees, works out tax and prints a report.",
        ),
        Sample(
            "sample-banking",
            "banking-java",
            "Money transfers",
            "Java",
            "A Spring service with its limits and its ledger.",
        ),
        Sample(
            "sample-payments",
            "transactions",
            "Payments",
            "Python",
            "A FastAPI service that saves payments to SQLite.",
        ),
        Sample(
            "sample-tutorial",
            "tutorial",
            "Flask tutorial",
            "Python",
            "The blog from the Flask documentation.",
        ),
        Sample(
            "sample-healthchecks",
            "healthchecks",
            "Healthchecks",
            "Python and JavaScript",
            "A real web service that watches scheduled jobs.",
        ),
        Sample(
            "sample-django",
            "django",
            "Django",
            "Python and JavaScript",
            "The whole web framework, to see a large city.",
        ),
    )
}


def unpack(sample, target):
    """Writes the files of a sample into a new folder."""
    shop = HERE / "shop"
    if sample.id == "sample-shop":
        files = {
            p.relative_to(shop).as_posix(): p.read_bytes()
            for p in sorted(shop.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts
        }
    else:
        with zipfile.ZipFile(HERE / f"{sample.name}.zip") as z:
            files = {name: z.read(name) for name in z.namelist()}
    for path, data in files.items():
        file = target / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
