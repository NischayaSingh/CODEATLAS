"""Which file an import leads to, for languages that import by address.

A TypeScript or Solidity file is read on its own, so its imports are left as
`import:./cart#total`. Once every file is known, this fills in the module they
mean, follows `export *`, and puts the address a router is mounted at in front of
its routes.
"""

import json
import posixpath
import re
from pathlib import Path, PurePosixPath

from ..adapters.script import SUFFIXES, name_of

SCRIPTS = SUFFIXES
SOLIDITY = (".sol",)
READ = (*SCRIPTS, *SOLIDITY)
CONFIG = re.compile(
    r"(^|/)(tsconfig(\.\w+)?\.json|jsconfig\.json|package\.json|remappings\.txt"
    r"|foundry\.toml)$"
)
ASSETS = re.compile(
    r"\.(css|scss|sass|less|styl|svg|png|jpe?g|gif|webp|ico|json|txt|md|html|wasm|graphql"
    r"|gql|woff2?|ttf|mp3|mp4|pdf|ya?ml)(\?.*)?$",
    re.IGNORECASE,
)


def settings(root, paths):
    """The files that say how imports are written, by path."""
    found = {}
    for path in paths:
        file = Path(root) / path
        if (
            CONFIG.search(path)
            and not file.is_symlink()
            and file.is_file()
            and file.stat().st_size < 200_000
        ):
            found[path] = file.read_text(encoding="utf-8-sig", errors="replace")
    return found


def relaxed(text):
    """JSON with comments and trailing commas, as tsconfig.json allows."""
    kept = re.sub(
        r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
        lambda m: m[0] if m[0][0] == '"' else " ",
        text,
        flags=re.S,
    )
    try:
        found = json.loads(re.sub(r",(\s*[}\]])", r"\1", kept))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def join(*parts):
    path = posixpath.normpath(posixpath.join(*parts))
    return "" if path == "." else path


class Modules:
    def __init__(self, sources, settings):
        self.stems = {}
        for path in sorted(sources, key=lambda p: (not p.endswith((".ts", ".tsx")), p)):
            if path.endswith(READ):
                self.stems.setdefault(path, path)
                stem = str(PurePosixPath(path).with_suffix(""))
                if not path.endswith(SOLIDITY):
                    self.stems.setdefault(stem, path)
        self.rules = []  # (folder it applies to, pattern, [addresses])
        self.packages = {}
        self.offered = []  # files that a published package starts from
        for path, text in sorted(settings.items()):
            folder = posixpath.dirname(path)
            name = posixpath.basename(path)
            if name == "package.json":
                self.package(folder, relaxed(text))
            elif name.endswith(".json"):
                self.compiler(folder, relaxed(text))
            else:
                for m in re.finditer(r"([\w@./-]+)=([\w@./-]+)", text):
                    self.rules.append((folder, m[1] + "*", [join(folder, m[2]) + "/*"]))
        self.rules.sort(key=lambda r: (-len(r[0]), -len(r[1])))

    def package(self, folder, data):
        name = data.get("name")
        if data.get("private") is not True:
            listed = [data.get("source"), data.get("main"), data.get("module")]
            listed += re.findall(r'"(\./[^"]+)"', json.dumps(data.get("exports")))
            for place in filter(lambda p: isinstance(p, str), listed):
                self.offered.append(join(folder, place))
                # What is published is built from src.
                built = re.sub(r"^(\./)?(dist|lib|build|out|es|esm|cjs)/", "", place)
                self.offered.append(join(folder, "src", built))
        if isinstance(name, str) and folder:
            main = data.get("source") or data.get("module") or data.get("main") or ""
            self.packages[name] = (folder, main if isinstance(main, str) else "")

    def compiler(self, folder, data):
        options = data.get("compilerOptions")
        if not isinstance(options, dict):
            return
        base = options.get("baseUrl")
        top = join(folder, base) if isinstance(base, str) else folder
        paths = options.get("paths")
        for pattern, targets in (paths if isinstance(paths, dict) else {}).items():
            if isinstance(targets, list):
                places = [join(top, t) for t in targets if isinstance(t, str)]
                self.rules.append((folder, pattern, places))
        if isinstance(base, str):
            self.rules.append((folder, "*", [join(top, "*")]))

    def file(self, address):
        """The file at an address, which may leave out its suffix or `index`."""
        bare = re.sub(r"\.(js|jsx|mjs|cjs)$", "", address)
        for option in (address, bare, join(address, "index"), join(bare, "index")):
            if option in self.stems:
                return self.stems[option]
        return ""

    def find(self, path, address):
        """The file an import in `path` means, or an empty string."""
        folder = posixpath.dirname(path)
        address = address.split("?")[0]
        if address.startswith("."):
            return self.file(join(folder, address))
        for applies, pattern, targets in self.rules:
            if applies and not path.startswith(applies + "/"):
                continue
            head, star, tail = pattern.partition("*")
            if star:
                if not (address.startswith(head) and address.endswith(tail)):
                    continue
                middle = address[len(head) : len(address) - len(tail) or None]
            elif address != pattern:
                continue
            else:
                middle = ""
            for target in targets:
                found = self.file(target.replace("*", middle, 1))
                if found:
                    return found
        for name, (home, main) in self.packages.items():
            if address == name:
                places = [join(home, main), join(home, "src"), join(home, "src/index")]
                return next(filter(None, map(self.file, [*places, home])), "")
            if address.startswith(name + "/"):
                rest = address[len(name) + 1 :]
                for place in (join(home, rest), join(home, "src", rest)):
                    if self.file(place):
                        return self.file(place)
        shortcut = re.match(r"[@~#]/(.+)", address)
        if shortcut or path.endswith(SOLIDITY):
            # No settings say where this starts; one matching file is enough.
            rest = shortcut[1] if shortcut else address
            while folder or rest:
                for start in (folder, join(folder, "src"), join(folder, "app")):
                    if self.file(join(start, rest)):
                        return self.file(join(start, rest))
                if not folder:
                    break
                folder = posixpath.dirname(folder)
        return ""


def package(address):
    """react-dom/client and @scope/kit/button by the package they belong to."""
    parts = address.removeprefix("node:").split("/")
    return "/".join(parts[: 2 if address.startswith("@") else 1]).replace(".", "_")


def connect(chunks, sources, settings):
    """Fill in every `import:` address of the files that have them."""
    modules = Modules(sources, settings)
    mine = {p: c for p, c in chunks.items() if p.endswith(READ)}
    if not mine:
        return
    missing = {}

    def place(path, value):
        if not value.startswith("import:"):
            return value
        address, _, name = value[7:].partition("#")
        found = modules.find(path, address)
        if found:
            return name_of(found) + ("." + name if name else "")
        if ASSETS.search(address):
            return ""
        if address.startswith("."):
            # A file that is generated, ignored or no longer there.
            missing[address] = True
            return ""
        kit = package(address)
        return kit + ("." + name if name and name != "default" else "")

    stars = {}
    for path, c in mine.items():
        mod = name_of(path)
        aliases = {k: place(path, v) for k, v in c["aliases"].items()}
        c["aliases"] = {k: v for k, v in aliases.items() if v}
        refs = []
        for q, kind, target, line in c["refs"]:
            target = place(path, target)
            if target:
                refs.append([q, kind, target, line])
        c["refs"] = refs
        stars[mod] = []
        for star in c.get("stars", []):
            found = modules.find(path, star[7:])
            if found:
                stars[mod].append(name_of(found))
            elif path.endswith(SOLIDITY):
                # `import "@oz/…/Ownable.sol"` brings in what the file is named for.
                name = PurePosixPath(star[7:]).stem
                c["aliases"].setdefault(f"{mod}.{name}", f"{package(star[7:])}.{name}")
        c["mounts"] = [
            [prefix, place(path, target), by]
            for prefix, target, by in c.get("mounts", [])
        ]
    held = {}
    for path, c in mine.items():
        mod = name_of(path) + "."
        names = {n["qualname"] for n in c["nodes"]} | c["aliases"].keys()
        names = {n[len(mod) :] for n in names if n.startswith(mod)}
        held[mod[:-1]] = {n for n in names if n and "." not in n and n != "default"}
    by_module = {name_of(p): c for p, c in mine.items()}
    for _ in range(5):  # a file may pass on what another one passes on
        changed = False
        for mod, sent in stars.items():
            for other in sent:
                for name in held.get(other, set()) - held[mod]:
                    by_module[mod]["aliases"][f"{mod}.{name}"] = f"{other}.{name}"
                    held[mod].add(name)
                    changed = True
        if not changed:
            break
    for place in modules.offered:
        path = modules.file(re.sub(r"(\.d)?\.\w+$", "", place))
        if path in mine:
            mod = name_of(path)
            names = [*sorted(held[mod]), "default"]
            mine[path]["public"] = [f"{mod}.{n}" for n in names]
    mount(by_module)


def mount(by_module):
    """Routes on a router carry the address the router is mounted at."""
    aliases = {}
    for c in by_module.values():
        aliases.update(c["aliases"])
    above = {}
    for mod, c in by_module.items():
        for prefix, target, by in c.get("mounts", []):
            for _ in range(6):
                if target not in aliases:
                    break
                target = aliases[target]
            home = target
            while home and home not in by_module:
                home = home.rpartition(".")[0]
            if not home:
                continue
            name = target[len(home) + 1 :] if home == mod else "*"
            above.setdefault((home, name), ((mod, by), prefix))

    def prefix(mod, name, depth=0):
        found = above.get((mod, name)) or (name != "app" and above.get((mod, "*")))
        if not found or depth > 6:
            return ""
        (outer, by), own = found
        if (outer, by) == (mod, name):
            return own
        return prefix(outer, by, depth + 1).rstrip("/") + "/" + own.strip("/")

    for mod, c in by_module.items():
        servers = dict(c.get("routes", []))
        renamed = {}
        for n in c["nodes"]:
            if n["kind"] != "endpoint" or n["qualname"] not in servers:
                continue
            start = prefix(mod, servers[n["qualname"]]).rstrip("/")
            if not start:
                continue
            verb, _, rest = n["qualname"].partition(" ")
            label = f"{verb} {start}/{rest.lstrip('/')}".rstrip("/")
            renamed[n["qualname"]] = label
            n["id"] = n["id"].rpartition("#")[0] + "#" + label
            n["name"] = re.sub(r"~\d+'*$", "", label)
            n["qualname"] = label
        named = {n["qualname"]: n for n in c["nodes"]}
        for ref in c["refs"]:
            ref[0] = renamed.get(ref[0], ref[0])
            answers = named.get(ref[2]) if ref[1] == "ROUTES_TO" else None
            if answers and answers["name"].endswith(" handler"):
                answers["name"] = re.sub(r"~\d+'*$", "", ref[0]) + " handler"
