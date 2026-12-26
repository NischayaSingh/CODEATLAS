"""Download everything scripts/accuracy.py is scored on, at pinned versions.

    python scripts/accuracy_sources.py <empty folder>

The TypeScript projects are in two groups. The rules were improved by reading the
mistakes made on "ts"; nobody has read the mistakes made on "ts-unseen", so that is
the score that says how well the rules do on a new project. Nothing downloaded is run.
"""

import hashlib
import io
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECTS = {
    "benchmarks": {
        "vitsalis/PyCG": "a159b6d8ee83542bef260c18472f47ff386268e4",
        "secure-software-engineering/SWARM-CG": "5929c0a36a9c8e8c6c7539dc412336cdf6c09e58",
    },
    "ts": {
        "honojs/hono": "e5918fd32b515eae9fdc6660b2213e301ff51aaf",
        "sindresorhus/ky": "1feef4d0774c3704a5bf1e36f3c9f4e10367b72a",
        "reduxjs/redux": "82edd722b27385c2a42713d4ce4b30c8cf512b5b",
        "colinhacks/zod": "43ef1883df72bf73116cd49c5f9e5be057a6ced1",
        "pmndrs/zustand": "6fd8b3920fcfeab8d3b977db40e548ff66e5264b",
    },
    "ts-unseen": {
        "axios/axios": "336118113ba94460b58e93842315e8701163ab9f",
        "date-fns/date-fns": "a9739fb3e5384a810e90d7376446f6d84ecc5029",
        "expressjs/express": "43fca52d28a422c8be48fd489cbd4f2d6152bab6",
        "unjs/h3": "238aa8ae9ec53ed0a70d37df9f0e525daaf62b1e",
        "immerjs/immer": "06364d1444eb72619418154391762dc589c65890",
        "sindresorhus/p-queue": "7f272ab5ff2254c0dc2537b7977e88ede1cd55e8",
        "TanStack/query": "2729d8771db4a75558ecacb68cbf365fdeea5039",
    },
    "sol": {
        "OpenZeppelin/openzeppelin-contracts": "2b7bc6f0a0e919d94291716647d6df32204ed40e",
        "PaulRBerg/prb-math": "e5b368fcc252c4020a36e0af744af55deb679aa4",
        "Vectorized/solady": "213c210e269b143b8e5728ac823aa71dbad2719d",
        "transmissions11/solmate": "89365b880c4f3c786bdd453d4b8e8fe410344a69",
        "Uniswap/v4-core": "bea7f6d1c11cd5dc4f0d5151ffa37a1c239feee6",
    },
}


def checkout(repo, commit, to):
    """One commit of a public repository, without its history."""
    if to.is_dir():
        return
    part = to.with_name("." + to.name)
    url = repo if repo.startswith("https://") else f"https://github.com/{repo}"
    subprocess.run(["git", "init", "-q", part], check=True)
    fetch = ["git", "-C", part, "fetch", "-q", "--depth", "1", url, commit]
    subprocess.run(fetch, check=True)
    subprocess.run(["git", "-C", part, "checkout", "-q", "FETCH_HEAD"], check=True)
    part.rename(to)


def released(spec, to):
    """A package as it was published, checked against its fingerprint."""
    if to.is_dir():
        return
    with urllib.request.urlopen(spec["sdist_url"], timeout=90) as answer:
        raw = answer.read()
    if hashlib.sha256(raw).hexdigest() != spec["sdist_sha256"]:
        raise ValueError(f"{to.name} is not the file that was published")
    part = to.with_name("." + to.name)
    with tarfile.open(fileobj=io.BytesIO(raw)) as packed:
        packed.extractall(part, filter="data")
    next(p for p in part.iterdir() if p.is_dir()).rename(to)
    part.rmdir()
    for old in to.rglob("*"):
        old.touch()  # temporary folders are swept of files with an old date


def main():
    top = Path(sys.argv[1])
    jobs = []
    with ThreadPoolExecutor(8) as pool:
        for group, projects in PROJECTS.items():
            (top / group).mkdir(parents=True, exist_ok=True)
            for repo, commit in projects.items():
                to = top / group / repo.rpartition("/")[2]
                jobs.append(pool.submit(checkout, repo, commit, to))
        for job in jobs:
            job.result()
        macro = top / "benchmarks" / "PyCG" / "evaluation" / "macro-benchmark"
        specs = tomllib.loads((macro / "projects.toml").read_text())
        (top / "python").mkdir(exist_ok=True)
        jobs = [
            pool.submit(checkout, s["repository"], s["commit"], top / "python" / name)
            if "commit" in s
            else pool.submit(released, s, top / "python" / name)
            for name, s in specs.items()
        ]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
