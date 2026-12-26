"""Solidity adapter: contracts, their functions and checks, and the state they keep.

A contract's state variables are its database, so reading and writing them is
recorded the way access to a table is.
"""

import re
from pathlib import PurePosixPath

from ..models import symbol
from .script import name_of
from .syntax import field, inside, last_line, line, named, text, tree

CONTRACTS = {
    "contract_declaration",
    "abstract_contract_declaration",
    "interface_declaration",
    "library_declaration",
}
ROUTINES = {
    "function_definition": "",
    "constructor_definition": "constructor",
    "modifier_definition": "",
    "fallback_receive_definition": "receive",
}
BRANCHES = {
    "if_statement",
    "for_statement",
    "while_statement",
    "do_while_statement",
    "catch_clause",
    "ternary_expression",
}
BUILTINS = set(
    """require assert revert keccak256 sha256 ripemd160 ecrecover addmod mulmod blockhash
    gasleft selfdestruct payable type address bool string bytes""".split()
)
# Objects the language provides, and Foundry's test tools.
GLOBALS = {"abi", "block", "msg", "tx", "vm", "console", "console2", "type"}
LOW_LEVEL = {"call", "delegatecall", "staticcall", "send"}
CHANGES = {"push", "pop", "add", "remove", "set", "increment", "decrement"}
VALUE = re.compile(r"(u?int|bytes)\d*$|(string|bool|address|bytes)$")


def plain(node):
    """An expression without the wrappers the grammar puts around it."""
    while node is not None and node.type in ("expression", "parenthesized_expression"):
        inner = named(node)
        if not inner:
            break
        node = inner[0]
    return node


def chain(node):
    node = plain(node)
    if node is None:
        return None
    if node.type == "identifier":
        name = text(node)
        return {"this": "self", "super": "super()"}.get(name, name)
    if node.type == "member_expression":
        head = chain(field(node, "object"))
        return head and head + "." + text(field(node, "property"))
    if node.type == "call_expression":
        head = chain(field(node, "function"))
        return head and head + "()"
    if node.type == "array_access":
        return chain(field(node, "base"))
    if node.type == "struct_expression":
        return chain(field(node, "type"))
    if node.type == "payable_conversion_expression":
        return "payable()"
    if node.type == "new_expression":
        name = field(node, "name")
        return text(name) + "()" if name else None
    if node.type == "primitive_type":
        return text(node)
    return None


def base_name(node):
    """The variable at the bottom of balances[user].amount."""
    node = plain(node)
    while node is not None:
        if node.type == "identifier":
            return text(node)
        inner = field(node, "base") or field(node, "object")
        if inner is None:
            return ""
        node = plain(inner)
    return ""


def declared(node):
    """The contract, or the contract an array or mapping holds, in a type."""
    if node is None:
        return ""
    value = field(node, "value_type")
    if value:
        return declared(value)
    found = next(inside(node, {"user_defined_type"}), None)
    return text(found) if found else ""


class Reader:
    def __init__(self, path, source, layer):
        self.path = path
        self.mod = name_of(path)
        self.lines = source.splitlines()
        self.nodes = []
        self.refs = []
        self.aliases = {}
        self.types = {}
        self.returns = {}
        self.bases = {}
        self.stars = []
        self.state = {}
        self.outlines = []
        self.taken = set()
        found = layer(path)
        words = PurePosixPath(path).name.lower()
        self.test = found == "test" or words.endswith(".t.sol")
        self.script = words.endswith(".s.sol") or "/script/" in "/" + path
        self.layer = "test" if self.test else "service"
        self.root = self.add("module", self.mod, "", 1, max(1, len(self.lines)))
        self.root.name = PurePosixPath(path).stem

    def add(self, kind, q, parent, start, end, name="", **more):
        while q in self.taken:
            q += "~" + str(start)
        self.taken.add(q)
        node = symbol(
            kind,
            "sol",
            self.path,
            q,
            parent_id=parent,
            start_line=start,
            end_line=end,
            layer=more.pop("layer", self.layer),
            **more,
        )
        if name:
            node.name = name
        node.metrics.sloc = sum(bool(x.strip()) for x in self.lines[start - 1 : end])
        self.nodes.append(node)
        return node

    def read(self, root):
        for item in root.named_children:
            if item.type == "import_directive":
                self.imported(item)
            elif item.type in CONTRACTS:
                self.contract(item)
            elif item.type == "function_definition":
                self.routine(item, self.root, "function")

    def imported(self, node):
        source = text(field(node, "source")).strip("'\"")
        if not source:
            return
        place = "import:" + source
        self.refs.append([self.mod, "IMPORTS", place, line(node)])
        listed = [
            (node.field_name_for_child(i), child)
            for i, child in enumerate(node.children)
        ]
        names = []
        for role, child in listed:
            if role == "import_name":
                names.append([text(child), text(child)])
            elif role == "alias" and names:
                names[-1][1] = text(child)
            elif role == "alias":
                # import "./Math.sol" as Math;
                self.aliases[self.mod + "." + text(child)] = place
                return
        if not names:
            self.stars.append(place)
        for name, local in names:
            self.aliases[self.mod + "." + local] = place + "#" + name

    def contract(self, node):
        name = text(field(node, "name"))
        facing = node.type == "interface_declaration"
        abstract = any(c.type == "abstract" for c in node.children)
        cls = self.add(
            "class",
            self.mod + "." + name,
            self.root.id,
            line(node),
            last_line(node),
            name=name,
        )
        if facing and not self.test:
            cls.layer = "util"
        q = cls.qualname
        above = [
            text(field(item, "ancestor"))
            for item in named(node, "inheritance_specifier")
        ]
        self.bases[q] = above
        for parent in above:
            self.refs.append([q, "INHERITS", parent, cls.start_line])
        body = field(node, "body")
        items = named(body) if body else []
        using = []
        for item in items:
            if item.type == "state_variable_declaration":
                self.variable(item, cls)
            elif item.type == "using_directive":
                using += [text(n) for n in inside(item, {"type_alias", "identifier"})][
                    :1
                ]
        opened = not (facing or self.test or node.type == "library_declaration")
        for item in items:
            if item.type in ROUTINES:
                made = self.routine(item, cls, "method", using)
                shown = {text(v) for v in named(item, "visibility")}
                if self.script:
                    made.is_entry_point = made.name in ("run", "setUp")
                elif above and named(item, "override_specifier") and opened:
                    # The contract it overrides, often a library's, calls it.
                    made.is_entry_point = True
                elif opened and not abstract:
                    made.is_entry_point = (
                        bool(shown & {"public", "external"})
                        or item.type == "fallback_receive_definition"
                    )
                if facing or not field(item, "body"):
                    made.layer = cls.layer
                    self.outlines.append(made.qualname)

    def variable(self, node, cls):
        name = text(field(node, "name"))
        kind = field(node, "type")
        fixed = any(
            c.type in ("constant", "immutable") for c in node.children
        ) or re.search(r"\b(constant|immutable)\b", text(node).split("=")[0])
        self.types[cls.qualname + "." + name] = declared(kind)
        if fixed:
            if name.isupper():
                self.add(
                    "constant",
                    cls.qualname + "." + name,
                    cls.id,
                    line(node),
                    last_line(node),
                    name=name,
                )
            return
        self.state[cls.qualname + "." + name] = cls.name + "." + name

    def routine(self, node, owner, kind, using=()):
        name = text(field(node, "name")) or ROUTINES[node.type] or "fallback"
        made = self.add(
            kind,
            owner.qualname + "." + name,
            owner.id,
            line(node),
            last_line(node),
            name=name,
        )
        q = made.qualname
        made.metrics.complexity = 1 + sum(
            n.type != "binary_expression" or text(field(n, "operator")) in ("&&", "||")
            for n in inside(node, BRANCHES | {"binary_expression"})
        )
        names = set()
        for p in named(node, "parameter"):
            label = text(field(p, "name"))
            names.add(label)
            self.types[q + "." + label] = declared(field(p, "type"))
        gives = field(node, "return_type")
        if gives:
            listed = [p for p in inside(gives, {"parameter"})]
            for p in listed:
                if field(p, "name"):
                    names.add(text(field(p, "name")))
                    self.types[q + "." + text(field(p, "name"))] = declared(
                        field(p, "type")
                    )
            kinds = [declared(field(p, "type")) for p in listed]
            if len(kinds) == 1 and kinds[0]:
                self.returns[q] = kinds[0]
        body = field(node, "body")
        for n in inside(body, {"variable_declaration"}) if body else []:
            label = text(field(n, "name"))
            names.add(label)
            self.types[q + "." + label] = declared(field(n, "type"))
        for item in named(node, "modifier_invocation"):
            label = named(item)[0] if named(item) else None
            if label is not None and text(label) not in self.bases.get(
                owner.qualname, []
            ):
                self.refs.append([q, "CALLS", text(label), line(item)])
            for given in named(item, "call_argument"):
                self.uses(given, q, names, using)
        if body:
            self.uses(body, q, names, using)
        return made

    def uses(self, node, q, names, using):
        """Calls, and what is read from or written to the contract's state."""

        def ref(kind, target, at):
            row = [q, kind, target, line(at)]
            if row not in self.refs[-12:]:
                self.refs.append(row)

        def write(at):
            name = base_name(at)
            if name and name not in names:
                ref("STATE_WRITE", name, at)

        for n in inside(
            node,
            {
                "call_expression",
                "new_expression",
                "assignment_expression",
                "augmented_assignment_expression",
                "update_expression",
                "unary_expression",
                "identifier",
            },
            {"assembly_statement", "type_name"},
        ):
            if n.type in ("assignment_expression", "augmented_assignment_expression"):
                left = plain(field(n, "left"))
                parts = named(left) if left.type == "tuple_expression" else [left]
                for part in parts:
                    write(part)
                    if n.type == "augmented_assignment_expression":
                        self.look(part, names, ref)
            elif n.type == "update_expression":
                write(field(n, "argument"))
            elif n.type == "unary_expression":
                if text(n).startswith("delete"):
                    inner = field(n, "argument")
                    write(inner)
            elif n.type == "new_expression":
                name = field(n, "name")
                if name is not None and declared(n):
                    ref("CALLS", declared(n), n)
            elif n.type == "call_expression":
                self.called(n, names, using, ref, write)
            elif n.type == "identifier":
                self.look(n, names, ref)

    def look(self, node, names, ref):
        node = plain(node)
        name = base_name(node)
        if not name or name in names or name in GLOBALS or name in ("this", "super"):
            return
        parent = node.parent
        if parent is not None and node.type == "identifier":
            if parent.type == "member_expression" and field(parent, "property") == node:
                return
            if parent.type in (
                "struct_field_assignment",
                "user_defined_type",
                "parameter",
            ):
                if (
                    field(parent, "name") == node
                    or parent.type != "struct_field_assignment"
                ):
                    return
            top = node
            while top.parent is not None and top.parent.type in (
                "expression",
                "array_access",
                "member_expression",
            ):
                if top.parent.type == "array_access" and plain(
                    field(top.parent, "index")
                ) == plain(top):
                    break
                top = top.parent
            if (
                top.parent is not None
                and top.parent.type == "assignment_expression"
                and field(top.parent, "left") == top
            ):
                return  # only written
        ref("STATE_READ", name, node)

    def called(self, node, names, using, ref, write):
        callee = plain(field(node, "function"))
        given = named(node, "call_argument")
        target = chain(callee)
        if not target:
            return
        head, last = target.split(".")[0], target.rsplit(".", 1)[-1]
        if "." not in target:
            # CarbonCredits(address) looks at an address as a contract, and
            # Listing(…) fills in a struct: neither runs anything.
            if target in BUILTINS or VALUE.match(target) or target[:1].isupper():
                return
            if target in names:
                return
            ref("CALLS", target, node)
            return
        if head in GLOBALS or head.removesuffix("()") in GLOBALS:
            return
        if last in LOW_LEVEL or last == "transfer" and len(given) == 1:
            ref("CALLS", "address." + last, node)
            return
        if last in CHANGES and callee.type == "member_expression":
            write(field(callee, "object"))
            if last in ("push", "pop"):
                return
        for library in using:
            ref("MAYBE_CALLS", library + "." + last, node)
        ref("CALLS", target, node)


def parse(item):
    from ..indexing.engine import layer

    path, source = item
    root = tree("sol", source)
    if root.type == "ERROR":
        raise SyntaxError("Invalid Solidity syntax")
    reader = Reader(path, source, layer)
    reader.read(root)
    return {
        "nodes": [n.model_dump() for n in reader.nodes],
        "refs": reader.refs,
        "aliases": reader.aliases,
        "bases": reader.bases,
        "tables": {},
        "types": reader.types,
        "returns": reader.returns,
        "stars": reader.stars,
        "state": reader.state,
        "outlines": reader.outlines,
    }
