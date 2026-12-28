"""Pack the demo projects that CodeAtlas brings along as samples.

Run `make demo` first. Only files that CodeAtlas reads go in, with their licences.
"""

import zipfile
from pathlib import Path

from codeatlas.indexing.engine import index
from codeatlas.indexing.samples import HERE

DEMO = Path(__file__).resolve().parents[1] / "demo"
# Where each comes from, and the licence files that have to go with it.
PROJECTS = {
    "banking-java": ("banking-java", []),
    "fortran-payroll": ("fortran-payroll", []),
    "transactions": ("transactions", []),
    "carddemo": ("carddemo/app", ["carddemo/LICENSE", "carddemo/NOTICE"]),
    "tutorial": ("flask/examples/tutorial", ["flask/LICENSE.txt"]),
    "healthchecks": ("healthchecks", ["healthchecks/LICENSE"]),
    "django": ("django/django", ["django/LICENSE", "django/LICENSE.python"]),
}


def pack(name):
    """The files of one project, by the name they get in its ZIP."""
    folder, licences = PROJECTS[name]
    root = DEMO / folder
    graph = index(root, persist=False)
    files = {path: (root / path).read_bytes() for path in graph.sources}
    files |= {path: (root / path).read_bytes() for path in graph.settings}
    return files | {Path(p).name: (DEMO / p).read_bytes() for p in licences}


def main():
    for name in PROJECTS:
        target = HERE / f"{name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for path, data in sorted(pack(name).items()):
                # A fixed date, so that the same code always gives the same file.
                z.writestr(zipfile.ZipInfo(path), data, zipfile.ZIP_DEFLATED, 9)
        print(f"{name}: {target.stat().st_size / 1000:,.0f} kB")


if __name__ == "__main__":
    main()
