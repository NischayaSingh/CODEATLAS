"""Small helpers over tree-sitter, for the languages read with its grammars."""

import warnings
from functools import lru_cache

from tree_sitter import Language, Parser


@lru_cache(maxsize=8)
def grammar(name):
    if name in ("ts", "tsx"):
        import tree_sitter_typescript as module

        found = module.language_tsx() if name == "tsx" else module.language_typescript()
    elif name == "js":
        import tree_sitter_javascript as module

        found = module.language()
    else:
        import tree_sitter_solidity as module

        found = module.language()
    with warnings.catch_warnings():
        # Some grammars still hand over a plain number, which works the same.
        warnings.simplefilter("ignore", DeprecationWarning)
        return Language(found)


def tree(name, source):
    return Parser(grammar(name)).parse(source.encode()).root_node


def text(node):
    return node.text.decode(errors="replace") if node else ""


def line(node):
    return node.start_point[0] + 1


def last_line(node):
    return node.end_point[0] + 1


def field(node, name):
    return node.child_by_field_name(name) if node else None


def named(node, *kinds):
    """The named children, of the given kinds when there are any."""
    return [c for c in node.named_children if not kinds or c.type in kinds]


def inside(node, kinds, stop=()):
    """Every descendant of the given kinds, without entering those in `stop`."""
    queue = list(reversed(node.children))
    while queue:
        at = queue.pop()
        if at.type in kinds:
            yield at
        if at.type not in stop:
            queue.extend(reversed(at.children))


def errors(root):
    return sum(1 for _ in inside(root, {"ERROR"})) if root.has_error else 0
