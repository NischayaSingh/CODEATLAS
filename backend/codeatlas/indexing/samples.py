"""Projects that come with CodeAtlas, to look around in before adding one's own.

They are kept as ZIP files of source code. scripts/samples.py makes them from demo/.
"""

import hashlib
import json
import logging
import lzma
import tempfile
import zipfile
from pathlib import Path
from threading import Lock
from typing import NamedTuple

from ..models import Graph
from .engine import VERSION, index

HERE = Path(__file__).parents[1] / "samples"


class Sample(NamedTuple):
    id: str
    name: str  # the project's name, and that of the folder it is read from
    title: str
    language: str
    about: str
    # Takes seconds to read, so the hosted copy stores what it made of it.
    large: bool = False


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
            True,
        ),
        Sample(
            "sample-django",
            "django",
            "Django",
            "Python and JavaScript",
            "The whole web framework, to see a large city.",
            True,
        ),
    )
}
making = Lock()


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


def folder(key):
    """Where the copy of a sample is that somebody added on this computer."""
    from .ingest import storage

    home = "5a" * 16
    if key != "sample-shop":
        home = hashlib.sha256(key.encode()).hexdigest()[:32]
    return storage() / home / SAMPLES[key].name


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


def ready(sample):
    """The map of a large sample that comes with it, unless it is from another version
    of the parsers. The text of the files is in the ZIP, so it is not kept twice."""
    try:
        packed = (HERE / "maps" / f"{sample.name}.json.xz").read_bytes()
    except OSError:
        return None
    data = json.loads(lzma.decompress(packed))
    if data["version"] != VERSION:
        return None
    with zipfile.ZipFile(HERE / f"{sample.name}.zip") as z:
        data["sources"] = {
            path: z.read(path).decode("utf-8-sig") for path in data["sources"]
        }
    return Graph.model_validate(data)


def prepare(sample):
    """Write the map that `ready` reads."""
    data = made_now(sample).model_dump(mode="json", exclude={"timings"})
    data["sources"] = list(data["sources"])
    target = HERE / "maps" / f"{sample.name}.json.xz"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(lzma.compress(json.dumps(data).encode(), preset=9))
    return target


def read(sample) -> Graph:
    graph = sample.large and ready(sample)
    if not graph:
        graph = made_now(sample)
    return graph


def made_now(sample) -> Graph:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / sample.name
        root.mkdir()
        unpack(sample, root)
        graph = index(root, persist=False)
    graph.id = sample.id
    return graph


def graph(key) -> Graph:
    """The map of a sample, which anyone may read."""
    from .store import shelved

    # One at a time, or a burst of visitors would each read the same project.
    with making:
        return shelved("sample/" + key, lambda: made(SAMPLES[key]))


def made(sample):
    if not sample.large:
        found = read(sample)
        return found, len(found.model_dump_json())
    from .store import fetch, keep

    file = HERE / f"{sample.name}.zip"
    digest = hashlib.sha256(file.read_bytes()).hexdigest()[:12]
    path = f"samples/{sample.id}-{digest}-{VERSION}.gz"
    try:
        return fetch(path)
    except Exception:  # not stored yet, or the storage does not answer
        found = read(sample)
    try:
        keep(path, found, again=True)
    except Exception:  # it is only read again next time
        logging.exception("Could not store a sample")
    return found, len(found.model_dump_json())
