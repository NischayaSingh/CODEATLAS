"""Measure cold indexing and a single edit against 1,000 Django source files."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from codeatlas.indexing.engine import index


def main():
    with TemporaryDirectory() as tmp:
        os.environ["CODEATLAS_DATA"] = str(Path(tmp) / "db")
        root = Path(tmp) / "sources"
        base = Path("demo/django")
        files = sorted(base.glob("django/**/*.py")) + sorted(base.glob("tests/**/*.py"))
        if len(files) < 1000:
            raise SystemExit("Run make demo first")
        for p in files[:1000]:
            dest = root / p.relative_to(base)
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(p, dest)
        start = perf_counter()
        g = index(root)
        print(
            f"Cold index: {len(g.sources)} files, {len(g.nodes)} symbols, {len(g.edges)} edges, {len(g.errors)} errors, {perf_counter() - start:.3f} s"
        )
        p = root / "django/__init__.py"
        p.write_text(p.read_text() + "\n# incremental index benchmark\n")
        start = perf_counter()
        g = index(root)
        assert g.sources["django/__init__.py"] == p.read_text()
        print(f"One file, comment-only edit: {perf_counter() - start:.3f} s")


if __name__ == "__main__":
    main()
