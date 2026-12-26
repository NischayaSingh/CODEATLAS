"""Tie tests to the APIs they call by URL, such as client.get("/orders/7/").

A test client reaches its endpoint through a web address, so no call edge joins the
two. Without this step every endpoint of a well-tested web app looks untested.
"""

import re
from functools import lru_cache

from ..models import symbol

# An address in quotes, whether plain, an f-string or with a host in front.
ADDRESS = re.compile(
    r"""(?:\b(?P<verb>get|post|put|patch|delete)\s*\(\s*[a-zA-Z]?)?["'](?:https?://[^/"'\s]+)?"""
    r"""(?P<url>/[^"'\s]*)["'](?P<joined>\s*[+%])?""",
    re.IGNORECASE,
)
SHARED = re.compile(r"(?:self|cls|this)\.(\w+)\s*(?::[^=]+)?=(?!=)\s*(.+)")
WHEN = r"(_?(each|all|class|method|module|function|test|suite))?$"
SETUP = re.compile(rf"set_?up\w*$|init(iali[sz]e)?(_\w+)?$|before{WHEN}", re.IGNORECASE)
CLEANUP = re.compile(rf"tear_?down|__|after{WHEN}", re.IGNORECASE)
PARAMETER = re.compile(r"<[^>]*>|\{[^}]*\}|\(\?P<\w+>[^)]*\)|\([^)]*\)|:\w+")


def is_test(node):
    """A test itself, rather than the file, class or helpers around it."""
    if node.lang == "py" and not node.name.lower().startswith("test"):
        return False
    if node.lang == "ts":
        return node.layer == "test" and bool(re.search(r"\.it~\d+'*$", node.qualname))
    if node.lang == "sol":
        return node.layer == "test" and bool(re.match("test|invariant", node.name))
    return runs_in_tests(node) and not CLEANUP.match(node.name)


def runs_in_tests(node):
    return (
        node.layer == "test"
        and node.kind in {"function", "method"}
        and not SETUP.match(node.name)
    )


def addresses(source):
    """Every (verb, path) a piece of test code mentions."""
    found = set()
    for m in ADDRESS.finditer(source):
        line = source[source.rfind("\n", 0, m.start()) + 1 : m.start()]
        if not m["verb"] and "assert" in line:
            # Where a reply should lead, not an address the test calls.
            continue
        url = m["url"].partition("?")[0]
        # "/orders/" + id goes on after the quote.
        if m["joined"] and "%" not in url:
            url += "{}"
        found.add(((m["verb"] or "").upper(), re.sub(r"%\w|%\(\w+\)\w", "{}", url)))
    return found


def route(name):
    """(verb, pattern, how much of it is fixed text) for an endpoint's name."""
    verb, _, path = name.partition(" ")
    path = "/" + path.lstrip("/").removeprefix("^").removesuffix("$").lstrip("/")
    fixed = PARAMETER.split(path)
    pattern = "[^/]+".join(map(re.escape, fixed)).removesuffix("/")
    return verb, pattern, len("".join(fixed).strip("/"))


def link_requests(graph, link, asked=()):
    """Join tests, and pages that fetch data, to the endpoints they ask for."""
    endpoints = [
        (*route(n.name), n)
        for n in graph.nodes.values()
        if n.kind == "endpoint" and n.layer != "test" and not n.name.startswith("PAGE ")
    ]
    exact = [(re.compile(p + "/?"), v, size, n) for v, p, size, n in endpoints]
    # A prefix may come from where the routes are mounted.
    mounted = [
        (re.compile(r"/[^ ]*" + p + "/?"), v, size, n)
        for v, p, size, n in endpoints
        if size
    ]

    @lru_cache(maxsize=None)
    def targets(verb, url):
        for routes in (exact, mounted):
            found = [(size, v, n) for p, v, size, n in routes if p.fullmatch(url)]
            if not found:
                continue
            most = max(size for size, _, _ in found)
            found = [(v, n) for size, v, n in found if size == most]
            same = [n for v, n in found if v == verb]
            return same or [n for v, n in found if not verb or v in ("ANY", "REQUEST")]
        return []

    for src, wanted, line in asked:
        verb, _, url = wanted.partition(" ")
        found = targets(verb, url)
        for endpoint in found:
            link(src, endpoint, "HTTP_CALLS", line, "heuristic")
        if not found and src.layer != "test":
            # An API that is not part of this project.
            away = symbol(
                "external_api", "ext", "", wanted, is_external=True, layer="external"
            )
            away = graph.nodes.setdefault(away.id, away)
            link(src, away, "HTTP_CALLS", line, "unresolved")
    if not endpoints:
        return
    shared = {}
    tests = []
    lines = {}
    for n in graph.nodes.values():
        if n.layer != "test" or n.kind not in {"function", "method"}:
            continue
        if n.path not in lines:
            lines[n.path] = graph.sources.get(n.path, "").splitlines()
        source = "\n".join(lines[n.path][n.start_line - 1 : n.end_line])
        # A helper such as login() leads its tests to the API it calls.
        if runs_in_tests(n):
            tests.append((n, source))
        # self.url = "/orders/" in setUp serves every test in the class.
        for name, value in SHARED.findall(source):
            for verb, url in addresses(value):
                shared.setdefault((n.parent_id, name), set()).add((verb, url))
    for n, source in tests:
        wanted = addresses(source)
        for name in set(re.findall(r"(?:self|cls|this)\.(\w+)", source)):
            wanted |= shared.get((n.parent_id, name), set())
        for verb, url in sorted(wanted):
            for endpoint in targets(verb, url):
                link(n, endpoint, "HTTP_CALLS", n.start_line, "heuristic")
