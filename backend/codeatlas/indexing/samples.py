"""Projects that come with CodeAtlas, to look around in before adding one's own.

They are kept as ZIP files of source code. scripts/samples.py makes them from demo/.
"""

import hashlib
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


def shop():
    """The files of the small shop, which are kept as they are."""
    home = HERE / "shop"
    return {
        p.relative_to(home).as_posix(): p.read_bytes()
        for p in sorted(home.rglob("*"))
        if p.is_file() and not {"__pycache__", ".pytest_cache"} & {*p.parts}
    }


def shop_version():
    return hashlib.sha256(repr(sorted(shop().items())).encode()).hexdigest()


# How the id of the small shop begins in the hosted version, for every visitor.
SHOP = hashlib.sha256(b"codeatlas:sample").hexdigest()[:8]


def newer_shop(graph):
    """The present files of the small shop, if this is a visitor's copy of an earlier
    one. Nobody can have edited it: edits are kept as versions, with ids of their own."""
    if not graph.id.startswith(SHOP) or graph.version_of:
        return None
    texts = {path: data.decode() for path, data in shop().items()}
    code = {path: text for path, text in texts.items() if path.endswith(".py")}
    now = {p: t for p, t in graph.sources.items() if p.endswith(".py")}
    return None if now == code else texts


def unpack(sample, target):
    """Writes the files of a sample into a new folder."""
    if sample.id == "sample-shop":
        files = shop()
    else:
        with zipfile.ZipFile(HERE / f"{sample.name}.zip") as z:
            files = {name: z.read(name) for name in z.namelist()}
    for path, data in files.items():
        file = target / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
