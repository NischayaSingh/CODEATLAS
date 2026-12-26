"""Statement trees for TypeScript, JavaScript and Solidity, read with tree-sitter."""

import re
from functools import lru_cache

from ..adapters.script import CLASSES, FUNCTIONS, chain, parse_as
from ..adapters.syntax import field, inside, last_line, line, named, text, tree
from .statements import Stmt

LOOPING = {"forEach", "map", "filter", "some", "every", "reduce", "flatMap", "find"}
AWAY = re.compile(r"(next|reject|Promise\.reject|done|cb|callback)\(\s*new\s+\w")
JSX = {"jsx_element", "jsx_self_closing_element", "jsx_fragment"}
# What the usual library modifiers check, for contracts that only inherit them.
MODIFIERS = {
    "onlyOwner": ("msg.sender != owner()", "Only the owner may do this"),
    "onlyRole": (
        "!hasRole({}, msg.sender)",
        "Only an account with role {} may do this",
    ),
    "onlyProxy": ("not called through the proxy", "Only through the proxy"),
    "whenNotPaused": ("paused()", "Paused"),
    "whenPaused": ("!paused()", "Not paused"),
}
OPPOSITE = {"<=": ">", ">": "<=", ">=": "<", "<": ">=", "==": "!=", "!=": "=="}


@lru_cache(maxsize=12)
def functions(path, source):
    """A file's functions, by the line they end on."""
    found = {}
    if path.endswith(".sol"):
        kinds = {
            "function_definition",
            "constructor_definition",
            "modifier_definition",
            "fallback_receive_definition",
        }
        root = tree("sol", source)
    else:
        kinds = FUNCTIONS
        root = parse_as(path, source)
    for n in inside(root, kinds):
        found.setdefault(last_line(n), []).append(n)
    return root, found


def label(node, limit=400):
    """A statement on one line, without the bodies of functions inside it."""
    said = text(node)
    cuts = []
    for n in inside(node, FUNCTIONS | CLASSES, FUNCTIONS | CLASSES):
        body = field(n, "body")
        if body is not None and body.type in ("statement_block", "class_body"):
            cuts.append(
                (body.start_byte - node.start_byte, body.end_byte - node.start_byte)
            )
    raw = node.text
    for a, b in reversed(cuts):
        raw = raw[:a] + "{…}".encode() + raw[b:]
    said = re.sub(r"\s*//[^\n]*(?=\n)", "", raw.decode(errors="replace"))
    return " ".join(said.split())[:limit]


def script_statements(source, node):
    _, ends = functions(node.path, source)
    choices = [
        f
        for f in ends.get(node.end_line, [])
        if node.start_line <= line(f) and field(f, "body") is not None
    ]
    if not choices:
        return []

    def called(f):
        holder = f.parent
        while holder is not None and holder.type in ("arguments", "call_expression"):
            holder = holder.parent
        own = field(f, "name") or field(holder, "name") or field(holder, "key")
        return own is not None and text(own).strip("'\"") == node.name

    func = next(filter(called, choices), choices[0])
    body = field(func, "body")
    if body.type != "statement_block":
        inner = body
        while inner.type == "parenthesized_expression" and named(inner):
            inner = named(inner)[0]
        run = callbacks(inner)
        return [run] if run else [given(inner, inner, "return ")]
    return block(body)


def given(statement, value, before=""):
    """A returned value; what is drawn on screen is told by its first element."""
    drawn = value if value is not None and value.type in JSX else None
    if drawn is None and value is not None:
        drawn = next(inside(value, JSX, FUNCTIONS), None)
        if drawn is not None and value.type not in ("parenthesized_expression",):
            drawn = None
    if drawn is not None:
        opening = next(
            inside(drawn, {"jsx_opening_element", "jsx_self_closing_element"}), None
        )
        tag = field(drawn, "name") or (field(opening, "name") if opening else None)
        said = f"return <{text(tag) if tag is not None else ''} …>"
    else:
        said = before + label(statement)
    return Stmt(
        line(statement),
        said,
        "return",
        "Return",
        col=statement.start_point[1],
        end=last_line(statement),
    )


def block(node):
    if node is None:
        return []
    items = named(node) if node.type == "statement_block" else [node]
    result = []
    for item in items:
        found = statement(item)
        if found:
            result.append(found)
    return result


def statement(s):
    kind = s.type
    where = {"col": s.start_point[1], "end": last_line(s)}
    if kind in ("comment", "empty_statement"):
        return None
    if kind == "labeled_statement":
        return statement(field(s, "body"))
    if kind == "statement_block":
        return Stmt(
            line(s), "{ … }", "block", "Block", branches=[("", block(s))], **where
        )
    if kind == "if_statement":
        other = field(s, "alternative")
        no = [c for c in named(other) if c.type != "comment"] if other else []
        return Stmt(
            line(s),
            "if " + label(field(s, "condition")),
            "if",
            "If",
            branches=[
                ("true", block(field(s, "consequence"))),
                ("false", block(no[0]) if no else []),
            ],
            **where,
        )
    if kind in ("for_statement", "for_in_statement", "while_statement"):
        body = field(s, "body")
        head = s.text[: body.start_byte - s.start_byte].decode(errors="replace")
        return Stmt(
            line(s),
            " ".join(head.split()),
            "loop",
            "While" if kind == "while_statement" else "For",
            branches=[("iterate", block(body))],
            **where,
        )
    if kind == "do_statement":
        return Stmt(
            line(s),
            "do … while " + label(field(s, "condition")),
            "loop",
            "Do",
            branches=[("iterate", block(field(s, "body")))],
            **where,
        )
    if kind == "switch_statement":
        cases = []
        waiting = []
        for case in named(field(s, "body"), "switch_case", "switch_default"):
            value = field(case, "value")
            waiting.append("case " + label(value) if value is not None else "default")
            inner = [
                c
                for i, c in enumerate(case.children)
                if case.field_name_for_child(i) == "body"
            ]
            if inner:
                found = [x for c in inner for x in block(c)]
                name = ", ".join([waiting[0], *(w[5:] or w for w in waiting[1:])])
                cases.append((name if "default" not in waiting else "default", found))
                waiting = []
        return Stmt(
            line(s),
            "switch " + label(field(s, "value")),
            "switch",
            "Switch",
            branches=cases,
            **where,
        )
    if kind == "try_statement":
        branches = [("try", block(field(s, "body")))]
        handler, last = field(s, "handler"), field(s, "finalizer")
        if handler is not None:
            branches.append(("error", block(field(handler, "body"))))
        if last is not None:
            branches.append(("finally", block(field(last, "body"))))
        return Stmt(line(s), "try", "try", "Try", branches=branches, **where)
    if kind == "return_statement":
        value = next(iter(named(s)), None)
        if value is not None and AWAY.match(text(value)):
            return Stmt(line(s), label(s), "raise", "Raise", **where)
        return given(s, value)
    if kind == "throw_statement":
        return Stmt(line(s), label(s), "raise", "Raise", **where)
    if kind in ("break_statement", "continue_statement"):
        return Stmt(line(s), label(s), kind.split("_")[0], **where)
    if kind in ("function_declaration", "class_declaration"):
        name = text(field(s, "name"))
        return Stmt(
            line(s), f"{kind.split('_')[0]} {name}", name="FunctionDef", **where
        )
    if kind == "expression_statement":
        value = next(iter(named(s)), None)
        if value is not None and value.type == "binary_expression":
            operator = text(field(value, "operator"))
            right = field(value, "right")
            if operator in ("&&", "||") and right.type in (
                "call_expression",
                "assignment_expression",
                "parenthesized_expression",
            ):
                # ready && start() is a short way to write an if.
                then = Stmt(line(right), label(right), end=last_line(right))
                condition = label(field(value, "left"))
                if operator == "||":
                    condition = f"!({condition})"
                return Stmt(
                    line(s),
                    f"if ({condition})",
                    "if",
                    "If",
                    branches=[("true", [then]), ("false", [])],
                    **where,
                )
        if AWAY.match(text(s)):
            return Stmt(line(s), label(s), "raise", "Raise", **where)
    if kind in ("expression_statement", "lexical_declaration", "variable_declaration"):
        run = callbacks(s)
        if run:
            return run
        made = next(inside(s, FUNCTIONS | CLASSES), None)
        if made is not None and re.match(
            r"(const|let|var)\s+\w+[^=]*=\s*(async\b\s*)?[(\w]", text(s)
        ):
            holder = made.parent
            if holder is not None and holder.type == "variable_declarator":
                name = text(field(holder, "name"))
                return Stmt(line(s), f"function {name}", name="FunctionDef", **where)
    return Stmt(line(s), label(s), **where)


def callbacks(s):
    """A call that runs a function written out in place, such as rows.forEach(…)."""
    found = []
    for n in inside(s, {"call_expression"}, FUNCTIONS | CLASSES):
        arguments = field(n, "arguments")
        for a in named(arguments) if arguments is not None else []:
            body = field(a, "body") if a.type in FUNCTIONS else None
            if body is not None and body.type == "statement_block":
                name = (chain(field(n, "function")) or "").rsplit(".", 1)[-1]
                found.append((name.removesuffix("()"), body))
    if not found:
        return None
    found.sort(key=lambda f: f[1].start_byte)
    first = found[0][0]
    where = {"col": s.start_point[1], "end": last_line(s)}
    if first in LOOPING:
        return Stmt(
            line(s),
            label(s),
            "loop",
            "For",
            branches=[("iterate", block(found[0][1]))],
            **where,
        )
    if len(found) > 1:
        # save().then(…).catch(…)
        names = ["try", *("error" if n == "catch" else n for n, _ in found[1:])]
        branches = [(n, block(b)) for n, (_, b) in zip(names, found, strict=True)]
        return Stmt(line(s), label(s), "try", "Try", branches=branches, **where)
    return Stmt(
        line(s),
        label(s),
        "block",
        "Block",
        branches=[("", block(found[0][1]))],
        **where,
    )


# Solidity ---------------------------------------------------------------------


def opposite(condition):
    """The condition under which a require turns the caller away."""
    simple = re.fullmatch(
        r"([^<>=!&|]+?)\s*(<=|>=|==|!=|<|>)\s*([^<>=!&|]+)", condition
    )
    if simple:
        return f"{simple[1].strip()} {OPPOSITE[simple[2]]} {simple[3].strip()}"
    if re.fullmatch(r"![\w.\[\]()]+", condition):
        return condition[1:]
    if re.fullmatch(r"[\w.\[\]]+(\([^()]*\))?", condition):
        return "!" + condition
    return f"!({condition})"


def flat(node):
    return " ".join(re.sub(r"//[^\n]*", "", text(node)).split())


def solidity_statements(source, node, own=()):
    _, ends = functions(node.path, source)
    func = next(
        (f for f in ends.get(node.end_line, []) if line(f) == node.start_line), None
    )
    if func is None:
        return []
    result = []
    for item in named(func, "modifier_invocation"):
        name = text(named(item)[0]) if named(item) else ""
        given = [flat(a) for a in named(item, "call_argument")]
        if name in MODIFIERS and name not in own:
            condition, said = MODIFIERS[name]
            role = given[0] if given else "?"
            away = Stmt(line(item), f'revert("{said.format(role)}")', "raise", "Raise")
            result.append(
                Stmt(
                    line(item),
                    f"if ({condition.format(role)})",
                    "if",
                    "If",
                    branches=[("true", [away]), ("false", [])],
                )
            )
        elif name:
            result.append(Stmt(line(item), flat(item)))
    return result + sol_block(field(func, "body"))


def sol_block(node):
    if node is None:
        return []
    items = named(node) if node.type in ("function_body", "block_statement") else [node]
    result = []
    for item in items:
        while item.type == "statement" and named(item):
            item = named(item)[0]
        found = sol_statement(item)
        if found:
            result.append(found)
    return result


def sol_statement(s):
    kind = s.type
    where = {"col": s.start_point[1], "end": last_line(s)}
    bodies = [
        c for i, c in enumerate(s.children) if s.field_name_for_child(i) == "body"
    ]
    if kind in ("comment", "statement", "unchecked"):
        return None
    if kind == "block_statement":
        return Stmt(
            line(s), "{ … }", "block", "Block", branches=[("", sol_block(s))], **where
        )
    if kind == "if_statement":
        return Stmt(
            line(s),
            f"if ({flat(field(s, 'condition'))})",
            "if",
            "If",
            branches=[
                ("true", sol_block(bodies[0]) if bodies else []),
                ("false", sol_block(bodies[1]) if len(bodies) > 1 else []),
            ],
            **where,
        )
    if kind in ("for_statement", "while_statement", "do_while_statement"):
        condition = field(s, "condition")
        if kind == "for_statement" and bodies:
            head = s.text[: bodies[0].start_byte - s.start_byte].decode(
                errors="replace"
            )
            head = " ".join(head.split())
        else:
            head = f"while ({flat(condition)})"
        return Stmt(
            line(s),
            head,
            "loop",
            "For" if kind == "for_statement" else "While",
            branches=[("iterate", sol_block(bodies[0]) if bodies else [])],
            **where,
        )
    if kind == "try_statement":
        attempt = field(s, "attempt")
        tried = Stmt(line(s), flat(attempt), end=last_line(attempt))
        branches = [("try", [tried, *(sol_block(bodies[0]) if bodies else [])])]
        for clause in named(s, "catch_clause"):
            branches.append(("error", sol_block(field(clause, "body"))))
        return Stmt(line(s), "try", "try", "Try", branches=branches, **where)
    if kind == "return_statement":
        return Stmt(line(s), flat(s), "return", "Return", **where)
    if kind == "revert_statement":
        return Stmt(line(s), flat(s), "raise", "Raise", **where)
    if kind == "expression_statement":
        said = flat(s)
        if said.rstrip(";") == "_":
            return None  # where the function itself runs, inside a modifier
        call = next(inside(s, {"call_expression"}), None)
        name = text(field(call, "function")) if call is not None else ""
        if name in ("require", "assert") and said.startswith(name):
            given = named(call, "call_argument")
            if given:
                words = flat(given[1]) if len(given) > 1 else ""
                away = f"revert({words});" if words[:1] in "\"'" else f"revert {words};"
                if name == "assert":
                    away = "revert Panic();"
                last = Stmt(
                    line(given[1]) if len(given) > 1 else line(s),
                    away,
                    "raise",
                    "Raise",
                    end=last_line(s),
                )
                return Stmt(
                    line(s),
                    f"if ({opposite(flat(given[0]))})",
                    "if",
                    "If",
                    branches=[("true", [last]), ("false", [])],
                    **where,
                )
        if name == "revert":
            return Stmt(line(s), said, "raise", "Raise", **where)
        return Stmt(line(s), said, **where)
    if kind in ("break_statement", "continue_statement"):
        return Stmt(line(s), flat(s), kind.split("_")[0], **where)
    return Stmt(line(s), flat(s)[:400], **where)
