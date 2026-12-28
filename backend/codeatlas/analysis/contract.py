"""What a change does to the promises of a project: what its API takes and gives, and
what its stored data looks like."""

import ast
import re

from pydantic import BaseModel

from . import meaning
from .intel import STORES


class Promise(BaseModel):
    """One difference that somebody outside the changed code may notice."""

    kind: str  # breaking, changed or added
    text: str
    path: str = ""
    line: int = 0


# The API --------------------------------------------------------------------


def handler(g, endpoint):
    for e in g.edges:
        if e.src == endpoint.id and e.kind == "ROUTES_TO":
            return g.nodes[e.dst]
    return None


def fields(g, node):
    """What a Python class of data holds: name to (type, whether it can be left out)."""
    source = g.sources.get(node.path, "")
    if not node.path.endswith(".py"):
        return {}
    found = meaning.python(source)[1].get(node.start_line)
    if not isinstance(found, ast.ClassDef):
        return {}
    return {
        s.target.id: (ast.unparse(s.annotation), s.value is not None)
        for s in found.body
        if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)
    }


def shapes(g, node, said):
    """The classes of data that a type names, such as Order in list[Order]."""
    wanted = set(re.findall(r"[A-Za-z_]\w+", said))
    if not wanted:
        return []
    known = [n for n in g.nodes.values() if n.kind == "class" and n.name in wanted]
    # One in the same file, if there are several of that name.
    known.sort(key=lambda n: (n.path != node.path, n.id))
    return list({n.name: n for n in reversed(known)}.values())


def body(old, new, a, b, was, now, taken):
    """How the data that an address takes or gives differs, as (kind, text)."""
    before = {n.name: n for n in shapes(old, a, was)}
    for after in shapes(new, b, now):
        if after.name not in before:
            continue
        one, two = fields(old, before[after.name]), fields(new, after)
        for name in one.keys() - two.keys():
            text = f"{after.name} no longer has {name}"
            # Sending more than is read does no harm; reading what is gone does.
            yield ("changed" if taken else "breaking"), text
        for name in two.keys() - one.keys():
            needed = taken and not two[name][1]
            text = f"{after.name} {'now needs' if needed else 'now also has'} {name}"
            yield ("breaking" if needed else "added"), text
        for name in one.keys() & two.keys():
            if one[name][0] != two[name][0]:
                text = f"{name} of {after.name} is {two[name][0]}, not {one[name][0]}"
                yield "breaking", text
            elif taken and one[name][1] and not two[name][1]:
                yield "breaking", f"{name} of {after.name} can no longer be left out"


def api(old, new):
    """What callers of the API will notice."""
    was, now = (
        {n.name: n for n in g.nodes.values() if n.kind == "endpoint"}
        for g in (old, new)
    )
    found = []

    def add(kind, text, node):
        found.append(
            Promise(kind=kind, text=text, path=node.path, line=node.start_line)
        )

    gone = [was[k] for k in was if k not in now]
    come = [now[k] for k in now if k not in was]
    for n in gone:
        runs = handler(old, n)
        other = next(
            (m for m in come if runs and (h := handler(new, m)) and h.id == runs.id),
            None,
        )
        if other:
            come.remove(other)
            add("breaking", f"{n.name} is now {other.name}", other)
        else:
            add("breaking", f"{n.name} is gone", n)
    for n in come:
        add("added", f"{n.name} is new", n)
    for key in was.keys() & now.keys():
        a, b = handler(old, was[key]), handler(new, now[key])
        if not a or not b:
            continue
        one, two = meaning.shape(old, a), meaning.shape(new, b)
        if not one or not two or one.params is None or two.params is None:
            continue
        for kind, text in meaning.signature(one, two):
            if "Depends(" in " ".join(p.said for p in two.params) and kind == "types":
                continue
            told = "added" if kind == "optional" else "breaking"
            add(told, f"{key}: {text[:1].lower()}{text[1:]}", b)
        takes = [" ".join(p.said for p in s.params) for s in (one, two)]
        for taken, first, second in (
            (True, *takes),
            (
                False,
                one.result + " ".join(one.wrappers),
                two.result + " ".join(two.wrappers),
            ),
        ):
            for kind, text in body(old, new, a, b, first, second, taken):
                add(kind, f"{key}: {text}", b)
        if one.result and two.result and one.result != two.result:
            add("breaking", f"{key}: gives {two.result}, not {one.result}", b)
    order = {"breaking": 0, "changed": 1, "added": 2}
    seen = {}
    for p in found:
        seen.setdefault(p.text, p)
    return sorted(seen.values(), key=lambda p: (order[p.kind], p.text))


# Protection -----------------------------------------------------------------


def protection(old, new, names):
    """Checks, permissions and the handling of errors that differ. `names` gives the
    ids that code had before it was renamed or moved."""
    found = []
    called = {
        old.nodes[was].name: new.nodes[now].name
        for now, was in names.items()
        if old.nodes[was].name != new.nodes[now].name
    }
    for n in new.nodes.values():
        was = old.nodes.get(names.get(n.id, n.id))
        if not was or n.layer == "test" or n.path not in new.sources:
            continue
        if meaning.excerpt(old, was) == meaning.excerpt(new, n):
            continue
        same = meaning.renaming(called)
        try:
            differ = list(meaning.protects(old, new, was, n, same))
        except (SyntaxError, ValueError, RecursionError):
            continue
        for kind, text in differ:
            said = f"{n.name}: {text[:1].lower()}{text[1:]}"
            found.append(Promise(kind=kind, text=said, path=n.path, line=n.start_line))
    order = {"access": 0, "checks": 1, "handling": 2}
    return sorted(found, key=lambda p: (order[p.kind], p.path, p.line))


# Stored data ----------------------------------------------------------------

MIGRATION = re.compile(r"(^|/)(migrations?|alembic/versions|flyway)/|\.sql$", re.I)
NAME = r"[\"'`\[]?(?:\w+\.)?(\w+)[\"'`\]]?"
SQL = [
    ("breaking", rf"drop\s+table\s+(?:if\s+exists\s+)?{NAME}", "Removes the table {0}"),
    ("breaking", rf"alter\s+table\s+{NAME}\s+drop\s+(?:column\s+)?(?:if\s+exists\s+)?"
     rf"(?!constraint|index|default){NAME}", "Removes {1} from {0}"),
    ("breaking", rf"alter\s+table\s+{NAME}\s+rename\s+(?:column\s+)?(?!to\b){NAME}\s+to\s+"
     rf"{NAME}", "{1} of {0} is now called {2}"),
    ("breaking", rf"alter\s+table\s+{NAME}\s+rename\s+to\s+{NAME}",
     "The table {0} is now called {1}"),
    ("changed", rf"alter\s+table\s+{NAME}\s+(?:alter|modify)\s+(?:column\s+)?{NAME}",
     "Changes {1} of {0}"),
    ("breaking", rf"alter\s+table\s+{NAME}\s+add\s+(?:column\s+)?(?!constraint|index)"
     rf"{NAME}[^;,]*?not\s+null(?![^;,]*default)",
     "Adds {1} to {0} without a value for the rows already there"),
    ("added", rf"alter\s+table\s+{NAME}\s+add\s+(?:column\s+)?(?!constraint|index){NAME}",
     "Adds {1} to {0}"),
    ("added", rf"create\s+table\s+(?:if\s+not\s+exists\s+)?{NAME}", "Adds the table {0}"),
]  # fmt: skip
DJANGO = {
    "RemoveField": ("breaking", "Removes {name} from {model_name}"),
    "DeleteModel": ("breaking", "Removes the table of {name}"),
    "RenameField": ("breaking", "{old_name} of {model_name} is now called {new_name}"),
    "RenameModel": ("breaking", "The table of {old_name} is now that of {new_name}"),
    "AlterField": ("changed", "Changes {name} of {model_name}"),
    "AddField": ("added", "Adds {name} to {model_name}"),
    "CreateModel": ("added", "Adds a table for {name}"),
}
ALEMBIC = {
    "drop_column": ("breaking", "Removes {1} from {0}"),
    "drop_table": ("breaking", "Removes the table {0}"),
    "alter_column": ("changed", "Changes {1} of {0}"),
    "rename_table": ("breaking", "The table {0} is now called {1}"),
    "add_column": ("added", "Adds a column to {0}"),
    "create_table": ("added", "Adds the table {0}"),
}


def added_lines(patch):
    """The lines that a patch adds, by file, each with its number in the new file."""
    found, path, at = {}, "", 0
    for row in patch.splitlines():
        if row.startswith("+++ "):
            path = re.sub(r"^b/", "", row[4:].split("\t")[0].strip().strip('"'))
        elif hunk := re.match(r"@@ -\S+ \+(\d+)", row):
            at = int(hunk[1])
        elif row.startswith("+"):
            found.setdefault(path, []).append((at, row[1:]))
            at += 1
        elif not row.startswith("-"):
            at += 1
    found.pop("/dev/null", None)
    return found


def steps(path, text):
    """What a migration does to the database: (kind, sentence, table, place in text)."""
    if path.endswith(".py"):
        # The way back is not what happens when it is applied.
        text = re.split(r"\ndef downgrade\b", text)[0]
        for found in re.finditer(r"migrations\.(\w+)\(", text):
            if found[1] not in DJANGO:
                continue
            depth, end = 1, found.end()
            while end < len(text) and depth:
                depth += (text[end] in "([{") - (text[end] in ")]}")
                end += 1
            given = text[found.end() : end]
            values = dict(re.findall(r"(\w+)\s*=\s*[\"'](\w+)[\"']", given))
            kind, said = DJANGO[found[1]]
            try:
                words = said.format(**values)
            except KeyError:
                continue
            if found[1] == "AddField" and not re.search(
                r"null=True|default=|ManyToMany", given
            ):
                kind = "breaking"
                words += " without a value for the rows already there"
            table = values.get("model_name") or values.get("name") or ""
            yield kind, words, values.get("old_name", table), found.start()
        for found in re.finditer(
            r"\bop\.(\w+)\(\s*[\"'](\w+)[\"'](?:\s*,\s*[\"'](\w+)[\"'])?", text
        ):
            if found[1] in ALEMBIC:
                kind, said = ALEMBIC[found[1]]
                words = said.format(found[2], found[3] or "a column")
                yield kind, words, found[2], found.start()
    taken = []
    for kind, pattern, said in SQL:
        for found in re.finditer(pattern, text, re.I):
            if any(a <= found.start() < b for a, b in taken):
                continue
            taken.append(found.span())
            yield kind, said.format(*found.groups()), found[1], found.start()


def data(g, patch):
    """What the migrations in a change do to stored data, and which code uses it."""
    found = []
    stores = [n for n in g.nodes.values() if n.kind in STORES]
    for path, rows in added_lines(patch).items():
        if not MIGRATION.search(path):
            continue
        text = "\n".join(row for _, row in rows)
        for kind, said, table, place in steps(path, text):
            same = [
                n
                for n in stores
                if n.name.lower().rpartition(".")[2] == table.lower()
                or n.name.lower().endswith("_" + table.lower())
            ]
            users = sorted(
                {
                    g.nodes[e.src].name
                    for e in g.edges
                    if e.kind in ("READS", "WRITES")
                    and e.dst in {n.id for n in same}
                    and g.nodes[e.src].layer != "test"
                }
            )
            if users and kind != "added":
                more = f" and {len(users) - 3} more" if len(users) > 3 else ""
                said += f". Used by {', '.join(users[:3])}{more}"
            line = rows[min(text[:place].count("\n"), len(rows) - 1)][0]
            found.append(Promise(kind=kind, text=said, path=path, line=line))
    order = {"breaking": 0, "changed": 1, "added": 2}
    return sorted(found, key=lambda p: (order[p.kind], p.path, p.line))
