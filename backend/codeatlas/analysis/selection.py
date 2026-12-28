"""Which existing tests to run for a change, and in what order.

Two signals are joined. Following the calls finds the tests that run the changed code,
but not those that reach it through a template or a framework. Comparing words finds
tests that speak of the same things, as in "Empirically Revisiting and Enhancing
IR-Based Test-Case Prioritization" (Peng, Shi and Zhang, ISSTA 2020).
"""

import keyword
import re
from collections import Counter, deque
from math import log, log2
from pathlib import PurePosixPath

from ..indexing.webtests import is_test
from .intel import CALLABLE, STRUCTURE

# Changed functions that are followed back to tests one by one.
MOST_FOLLOWED = 60
# Tests listed for their words alone, and how close to the best match they must be.
MOST_RELATED = 20
CLOSE = 0.4
# With fewer tests than this found by calls, the test file of that name is added.
FEW = 10
MOST_BESIDE = 100
# Later places count for less and less: 1/(SOFT + place).
SOFT = 5
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
PARTS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
DULL = {w.lower() for w in keyword.kwlist}
DULL |= set(
    """self cls str int float bool dict list tuple set object type len isinstance super
    print range none true false test tests def return assert raises pytest value name
    args kwargs function const let var expect describe public private void string new
    this null undefined import require""".split()
)


def words(text, dull=DULL):
    """Names as written, and the words they are made of."""
    found = []
    for name in IDENTIFIER.findall(text):
        whole = name.strip("_").lower()
        parts = [p.lower() for p in PARTS.findall(name) if len(p) > 2]
        found += [w for w in {whole, *parts} if w and w not in dull]
    return found


def own_text(g, node, lines):
    if node.path not in lines:
        lines[node.path] = g.sources.get(node.path, "").splitlines()
    return "\n".join(lines[node.path][node.start_line - 1 : node.end_line])


def alike(g, changed, wording):
    """How well the words of each test match those of the change (BM25)."""
    lines = {}
    code = [g.nodes[i] for i in changed if g.nodes[i].layer != "test"]
    code = [n for n in code if n.kind not in ("file", "module", "package", "domain")]
    if not wording:
        wording = "\n".join(own_text(g, n, lines) for n in code[:MOST_FOLLOWED])
    asked = Counter(dict.fromkeys(words(wording), 1.0))
    for n in code:
        above = g.nodes.get(n.parent_id)
        for name in [
            n.name,
            *([above.name] if above and above.kind == "class" else []),
        ]:
            for w in set(words(name, ())):
                asked[w] = 2.0
    if not asked:
        return {}
    docs = {}
    homes = {PurePosixPath(n.path).stem.lower() for n in code if n.path}
    for n in g.nodes.values():
        if is_test(n):
            stem = PurePosixPath(n.path).stem
            said = f"{stem} {n.qualname.rpartition('.')[2]} " + own_text(g, n, lines)
            docs[n.id] = Counter(
                w for w in words(said, ()) if w in asked or w not in DULL
            )
    if not docs:
        return {}
    sizes = {i: sum(c.values()) for i, c in docs.items()}
    usual = sum(sizes.values()) / len(sizes) or 1
    held = Counter(w for c in docs.values() for w in c if w in asked)
    scores = {}
    for i, c in docs.items():
        total = 0.0
        for w, weight in asked.items():
            if often := c.get(w):
                rare = log(1 + (len(docs) - held[w] + 0.5) / (held[w] + 0.5))
                damp = often + 1.2 * (0.25 + 0.75 * sizes[i] / usual)
                total += weight * rare * often * 2.2 / damp
        if at_home(g.nodes[i].path, homes):
            total = 1.5 * total + 0.01
        if total:
            scores[i] = total
    return scores


def at_home(path, homes):
    """Whether a test file is named after a changed one: test_filters, filters."""
    stem = PurePosixPath(path).stem.lower()
    own = re.sub(r"^tests?_?|[_.]?(?:tests?|spec)$", "", stem)
    return len(own) > 2 and any(
        own == h or len(own) > 4 and (h.startswith(own) or own.startswith(h + "_"))
        for h in (h.strip("_") for h in homes)
        if len(h) > 2
    )


def near(g, net, changed, tests):
    """How directly each test runs the changed code.

    A test counts for more the fewer steps it is away, the surer those steps are, and
    the fewer other tests reach the same code.
    """
    wanted = set(tests)
    score = dict.fromkeys(tests, 0.0)
    code = [i for i in sorted(changed) if g.nodes[i].layer != "test"]
    code = [i for i in code if g.nodes[i].kind in CALLABLE] or code
    for at in code[:MOST_FOLLOWED]:
        seen = {at: (0, 1.0)}
        queue = deque([at])
        while queue:
            to = queue.popleft()
            steps, sure = seen[to]
            for before in net.predecessors(to):
                edge = net[before][to]["edge"]
                if before in seen or edge.kind in STRUCTURE:
                    continue
                seen[before] = steps + 1, sure * edge.confidence
                queue.append(before)
        found = [i for i in seen if i in wanted and i != at]
        for i in found:
            steps, sure = seen[i]
            score[i] += sure / steps / log2(1 + len(found))
    return score


def importers(g, changed):
    """Tests in files that import a changed file, whether or not a call was found."""
    paths = {g.nodes[i].path for i in changed if g.nodes[i].layer != "test"} - {""}
    files = {
        g.nodes[e.src].path
        for e in g.edges
        if e.kind == "IMPORTS" and g.nodes[e.dst].path in paths
    }
    return {n.id for n in g.nodes.values() if n.path in files and is_test(n)}


def choose(g, net, changed, reached, wording="", wide=False):
    """The tests to run, best first, and those chosen for their words alone.

    `wide` is for a change whose links are mostly guesses. More tests are then added at
    the end: a run that is too long costs minutes, and a missed test costs more."""
    text = alike(g, changed, wording)
    best = max(text.values(), default=0)
    listed = set(reached)
    related = [i for i in sorted(text, key=lambda i: (-text[i], i)) if i not in listed]
    alone = [i for i in related[:MOST_RELATED] if text[i] >= CLOSE * best]
    if len(listed) < FEW:
        # Calls lead almost nowhere, so the matching test file is worth a run.
        homes = {PurePosixPath(g.nodes[i].path).stem.lower() for i in changed}
        beside = [i for i in related if at_home(g.nodes[i].path, homes)]
        alone = [*dict.fromkeys([*alone, *beside[:MOST_BESIDE]])]
    related = alone
    calls = near(g, net, changed, reached)
    order = dict.fromkeys([*reached, *related], 0.0)
    for scores in (calls, text):
        ranked = sorted(
            (i for i in order if scores.get(i)), key=lambda i: (-scores[i], i)
        )
        for place, i in enumerate(ranked):
            order[i] += 1 / (SOFT + place)
    chosen = sorted(order, key=lambda i: (-order[i], i))
    if wide:
        beside = importers(g, changed)
        close = [i for i in text if text[i] >= CLOSE / 2 * best]
        more = {*beside, *close} - order.keys()
        ranked = sorted(more, key=lambda i: (i not in beside, -text.get(i, 0), i))
        added = ranked[:MOST_BESIDE]
        chosen += added
        related = [*related, *added]
    return chosen, set(related)
