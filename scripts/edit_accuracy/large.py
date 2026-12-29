"""Edits to two large projects, and how to tell a right answer about each.

networkx is a library of nearly 600 files that comes with the setup of CodeAtlas. The
other one is CodeAtlas itself, in Python and TypeScript. The patterns were written
before a model was asked about any of these edits. Three of them were too narrow: they
refused an answer that running the edit bears out. They are marked below.
"""

from cases import ANY, Case

NX = "networkx/algorithms/"
API, SHOWN = "backend/codeatlas/api.py", "frontend/src/lib/"
GAP = "backend/codeatlas/indexing/coverage.py"
CRASH = r"error|rais|exception|crash|fail|500"
LESS = r"\bno\b|not|n't|without|omit|exclu|drop|miss|empty|\[\]|lose|lost|only|absent"

NETWORKX = [
    Case(
        "nx-density-one",
        "networkx",
        "density() no longer returns 0 for a graph of one node",
        [
            (
                "networkx/classes/function.py",
                "    if m == 0 or n <= 1:\n        return 0\n    d = m / (n * (n - 1))",
                "    if m == 0 or n < 1:\n        return 0\n    d = m / (n * (n - 1))",
            )
        ],
        r"self[- ]?loop|one[- ]node|single|n ?={1,3} ?1|1 node",
        r"\b0\b|zero",
        r"ZeroDivision|divi",
    ),
    Case(
        "nx-core-exclusive",
        "networkx",
        "k_core() leaves out the nodes whose core number is exactly k",
        [
            (
                NX + "core.py",
                "    def k_filter(v, k, c):\n        return c[v] >= k\n",
                "    def k_filter(v, k, c):\n        return c[v] > k\n",
            )
        ],
        ANY,
        r"includ|contain|return|keep|kept|node|triangle",
        LESS,
    ),
    Case(
        "nx-generations-stay",
        "networkx",
        "topological_generations() no longer strikes finished nodes off its list",
        [
            (
                NX + "dag.py",
                "                    zero_indegree.append(child)\n"
                "                    del indegree_map[child]\n        yield",
                "                    zero_indegree.append(child)\n        yield",
            )
        ],
        r"edge|->|→|acyclic|DAG|child|depend|chain",
        ANY,
        r"Unfeasible|cycle|" + CRASH,
    ),
    Case(
        "nx-triangle-loop",
        "networkx",
        "Self-loops are no longer left out when triangles are counted",
        [
            (
                NX + "cluster.py",
                "        gen_degree = Counter(len(vs & (set(G[w]) - {w})) for w in vs)\n"
                "        ntriangles = sum(k * val for k, val in gen_degree.items())\n"
                "        yield (v, len(vs), ntriangles, gen_degree)",
                "        gen_degree = Counter(len(vs & set(G[w])) for w in vs)\n"
                "        ntriangles = sum(k * val for k, val in gen_degree.items())\n"
                "        yield (v, len(vs), ntriangles, gen_degree)",
            )
        ],
        r"self[- ]?loop|loop|\((\w+), ?\1\)",
        ANY,
        ANY,
    ),
    Case(
        "nx-semi-eulerian",
        "networkx",
        "is_semieulerian() no longer rules out Eulerian graphs",
        [
            (
                NX + "euler.py",
                "    return has_eulerian_path(G) and not is_eulerian(G)",
                "    return has_eulerian_path(G)",
            )
        ],
        # Widened after an answer spoke of a complete graph with a degree of 4.
        r"eulerian|cycle|triangle|circuit|even|complete|degree \d*[02468]\b",
        r"false",
        r"true",
    ),
    Case(
        "nx-bfs-no-shortcut",
        "networkx",
        "The search for a component no longer stops early once all nodes are seen",
        [
            (
                NX + "components/connected.py",
                "                    nextlevel.append(w)\n"
                "            if len(seen) == n:\n                return seen\n"
                "    return seen",
                "                    nextlevel.append(w)\n    return seen",
            )
        ],
    ),
    Case(
        "nx-connected-empty",
        "networkx",
        "is_connected() no longer refuses a graph without nodes",
        [
            (
                NX + "components/connected.py",
                "    n = len(G)\n    if n == 0:\n"
                "        raise nx.NetworkXPointlessConcept(\n"
                '            "Connectivity is undefined for the null graph."\n        )\n'
                "    return len(next(connected_components(G))) == n",
                "    n = len(G)\n    return len(next(connected_components(G))) == n",
            )
        ],
        r"empty|null|no nodes|zero|0 nodes|nx\.Graph\(\)|without",
        r"Pointless|undefined",
        r"StopIteration",
    ),
    Case(
        "nx-density-rewritten",
        "networkx",
        "density() works out the same number in one step",
        [
            (
                "networkx/classes/function.py",
                "    d = m / (n * (n - 1))\n    if not G.is_directed():\n"
                "        d *= 2\n    return d",
                "    pairs = n * (n - 1)\n"
                "    return m / pairs if G.is_directed() else 2 * m / pairs",
            )
        ],
    ),
    Case(
        "nx-smallest-first",
        "networkx",
        "greedy_color() begins with the nodes of the lowest degree",
        [
            (
                NX + "coloring/greedy_coloring.py",
                "    return sorted(G, key=G.degree, reverse=True)",
                "    return sorted(G, key=G.degree)",
            )
        ],
        ANY,
        ANY,
        r"colou?r|low|small|order|\d",
    ),
    Case(
        "nx-same-node",
        "networkx",
        "dijkstra_path_length() no longer treats a way from a node to itself apart",
        [
            (
                NX + "shortest_paths/weighted.py",
                '        raise nx.NodeNotFound(f"Node {source} not found in graph")\n'
                "    if source == target:\n        return 0\n"
                "    weight = _weight_function(G, weight)\n"
                "    length = _dijkstra(G, source, weight, target=target)",
                '        raise nx.NodeNotFound(f"Node {source} not found in graph")\n'
                "    weight = _weight_function(G, weight)\n"
                "    length = _dijkstra(G, source, weight, target=target)",
            )
        ],
    ),
    Case(
        "nx-odd-nodes",
        "networkx",
        "has_eulerian_path() accepts up to two odd nodes, after it knows there are some",
        [
            (
                NX + "euler.py",
                "        return sum(d % 2 == 1 for v, d in G.degree()) == 2 and",
                "        return sum(d % 2 == 1 for v, d in G.degree()) <= 2 and",
            )
        ],
    ),
    Case(
        "nx-forest-cycles",
        "networkx",
        "is_forest() accepts components with more edges than a tree has",
        [
            (
                NX + "tree/recognition.py",
                "    return all(len(c) - 1 == sum(1 for _ in G.edges(c)) for c in",
                "    return all(len(c) - 1 <= sum(1 for _ in G.edges(c)) for c in",
            )
        ],
        r"cycle|cyclic|triangle|loop|extra edge|more edges",
        r"false",
        r"true",
    ),
]
CODEATLAS = [
    Case(
        "ca-search-tests",
        "codeatlas",
        "The search no longer lists tests after other code",
        [
            (
                API,
                'found.append((rank, n.layer == "test", len(name), name, n.id))',
                "found.append((rank, len(name), name, n.id))",
            )
        ],
        r"test",
        ANY,
        r"test|short|name|first|before|ahead",
    ),
    Case(
        "ca-last-line",
        "codeatlas",
        "The last line of a function no longer counts as part of it",
        [
            (
                API,
                "if n.path == path and n.start_line <= line <= n.end_line",
                "if n.path == path and n.start_line <= line < n.end_line",
            )
        ],
        r"last|final|end|one[- ]line|single[- ]line|equal",
        ANY,
        r"null|none|enclos|parent|contain|module|file|outer|" + LESS,
    ),
    Case(
        "ca-own-circle",
        "codeatlas",
        "A function that only calls itself is no dependency cycle any more",
        [
            (
                API,
                "if len(group) > 1 or any(net.has_edge(node, node) for node in group)",
                "if len(group) > 1",
            )
        ],
        # Widened after an answer spoke of an edge from `a` to `a`.
        r"itself|self|recurs|from (\S+) to \1",
        ANY,
        LESS,
    ),
    Case(
        "ca-one-fifth",
        "codeatlas",
        "Unread files are not mentioned when they are exactly a fifth of the read ones",
        [
            (
                GAP,
                "    if sum(skipped.values()) * 5 < files:",
                "    if sum(skipped.values()) * 5 <= files:",
            )
        ],
        r"fifth|20 ?%|exactly|equal|==|\b5\b|\b10\b",
        r"warn|message|say|return|gap|text|cannot read|includ|report|show",
        LESS,
    ),
    Case(
        "ca-frontier",
        "codeatlas",
        "Looking for neighbours goes back to nodes that were seen before",
        [(API, "        frontier = nxt - seen\n", "        frontier = nxt\n")],
    ),
    Case(
        "ca-no-links",
        "codeatlas",
        "The share of unknown links is divided by the number of links, also if that is 0",
        [(API, "        / max(1, len(links)),", "        / len(links),")],
        r"no (?:\S+ ){0,4}(?:links?|edges?|relation)|without|empty|zero|0|only",
        ANY,
        r"ZeroDivision|" + CRASH,
    ),
    Case(
        "ca-link-place",
        "codeatlas",
        "A link no longer says which symbol was selected",
        [
            (
                SHOWN + "link.ts",
                '  if (link.at) q.set("at", link.at);\n  return "#" + q.toString();',
                '  return "#" + q.toString();',
            )
        ],
        r"\bat\b|select|symbol",
        ANY,
        LESS,
    ),
    Case(
        "ca-file-in-root",
        "codeatlas",
        "A common file name at the top of a project gets a folder that it has not",
        [
            (
                SHOWN + "names.ts",
                'return folder && COMMON.test(name) ? folder + "/" + name : name;',
                'return COMMON.test(name) ? folder + "/" + name : name;',
            )
        ],
        r"index|main|page|root|no folder|without|utils|types",
        ANY,
        r"undefined|/index|/main",
    ),
    Case(
        "ca-empty-code",
        "codeatlas",
        "An empty block of code in an answer is shown",
        [
            (
                SHOWN + "answer.ts",
                "    if (!kept.some((l) => l.trim())) return;\n",
                "",
            )
        ],
        # Widened after an answer said that this happens to every text, as it does.
        ANY,
        ANY,
        r"empty|code|block|\"\"",
    ),
    Case(
        "ca-other-none",
        "codeatlas",
        "partly() speaks of the other files when there are none",
        [
            (
                SHOWN + "detection.ts",
                '  if (!broken || left <= 0) return "";',
                '  if (!broken || left < 0) return "";',
            )
        ],
        r"all|equal|same|every|=|both|\b(\d) of \1\b|\((\d), ?\2\)",
        r"empty|\"\"|nothing|no (?:message|text)|''|blank",
        r"other 0|\b0\b|incomplete|message",
    ),
    Case(
        "ca-home",
        "codeatlas",
        "An empty project ID is compared with an empty text",
        [
            (
                SHOWN + "link.ts",
                '  if (!link.repo) return "#home";',
                '  if (link.repo === "") return "#home";',
            )
        ],
    ),
    Case(
        "ca-always-a-name",
        "codeatlas",
        "fileName() trusts that a split text has a last part",
        [
            (
                SHOWN + "names.ts",
                '  const name = parts.pop() ?? "";',
                "  const name = parts.pop()!;",
            )
        ],
    ),
]
