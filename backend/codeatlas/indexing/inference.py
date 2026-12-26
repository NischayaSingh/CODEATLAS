"""Follow declared and returned types to resolve calls made through objects.

The resolver asks here only after plain name lookup has failed, and accepts an
answer only when it is a symbol in the index, so this can add an edge but never
redirect one. Where no declaration says what a value is, nothing is guessed.

A recorded type is the text of an annotation, or of the call that produced the
value. Markers tell the other sources apart:
    ~x  what calling x gives (a `with` block, Java's `var`)
    *x  an item of x (a loop variable)
    =x  whatever x is (an alias such as `repo = self.repo`)
    {}  an object whose functions are indexed under the function that returns it
    {=}x  what a React context x was given
    #x  a class called x, seen in every call that gives this parameter a value
    ^x  one of several classes that all come from x
    @x  whatever the parameter x, of some function, is
"""

import re

MAX_DEPTH = 8
# Java wrappers that hand back the object they hold.
UNWRAPPERS = {"get", "orElse", "orElseGet", "orElseThrow"}
# What a Django query returns one row of.
ROWS = {"get", "create", "first", "last", "earliest", "latest"}
CONTAINERS = (
    "list|List|set|Set|frozenset|FrozenSet|tuple|Tuple|deque|Deque|Sequence"
    "|Iterable|Iterator|Collection|AsyncIterable|AsyncIterator|QuerySet"
)


def unwrap(text):
    """The class a type annotation stands for: Optional[X] and X | None are X."""
    text = text.strip().strip("'\"")
    wrapped = re.fullmatch(
        r"(?:[\w.]*\.)?(?:Optional|Annotated)[\[<]\s*([^,]+?)\s*(?:,.*)?[\]>]", text
    )
    if wrapped:
        return unwrap(wrapped[1])
    if "|" in text:
        choices = [p.strip() for p in text.split("|") if p.strip() != "None"]
        return unwrap(choices[0]) if len(choices) == 1 else ""
    generic = re.fullmatch(r"([\w.]+)[\[<].*[\]>]", text)
    if generic:
        # Repo[int] is a Repo; list[Repo] is a list, not a Repo.
        name = generic[1].rsplit(".", 1)[-1]
        return "" if re.fullmatch(CONTAINERS, name) else generic[1]
    return text


def element(text):
    """The item type of a container annotation, or an empty string."""
    text = text.strip().strip("'\"")
    found = re.fullmatch(
        rf"(?:[\w.]*\.)?(?:{CONTAINERS})[\[<]\s*['\"]?([\w.]+)['\"]?"
        r"(?:\s*,\s*\.\.\.)?\s*[\]>]",
        text,
    )
    return found[1] if found else ""


class Inference:
    def __init__(self, byq, types, returns, bases, wildcards, lookup, follow):
        self.byq = byq
        self.types = types
        self.returns = returns
        self.bases = bases
        self.wildcards = wildcards
        self.lookup = lookup
        self.follow = follow
        # Methods read like a value: `order.total` gives what `total` returns.
        self.getters = set()
        # Names and parents are settled before the first question, so each is
        # worked out once. Types and return values are not: they are still filled in.
        self.names = {}
        self.lines = {}
        self.module = ""
        self.java = self.closures = False

    def resolve(self, scope, module, target, java=False, closures=False):
        """The indexed symbol that `target`, called inside `scope`, refers to."""
        if "." not in target:
            return None
        self.module = module
        self.java = java
        self.closures = closures
        found = self.callee(scope, target, 0)
        return found if found in self.byq else None

    def model(self, scope, module, expression):
        """The class of the object that `expression`, used in `scope`, holds."""
        self.module = module
        self.java = self.closures = False
        return self.walk(scope, expression.split("."), 0)

    def named(self, scope, name):
        """A class or function by the name `scope` sees it under."""
        key = scope, name
        if key not in self.names:
            self.names[key] = self.find(scope, name)
        return self.names[key]

    def find(self, scope, name):
        found = self.follow(self.lookup(scope, name))
        outer = scope
        while found not in self.byq and outer:
            for prefix in self.wildcards.get(outer, []):
                candidate = self.lookup(scope, prefix) + "." + found
                if candidate in self.byq:
                    return candidate
            outer = outer.rpartition(".")[0]
        return found

    def held(self, scope, name):
        """A value declared at the top of a file, which is no symbol of its own."""
        found = self.named(scope, name)
        return found if found != name else scope.split(".")[0] + "." + name

    def enclosing(self, scope):
        while scope and scope not in self.bases:
            scope = scope.rpartition(".")[0]
        return scope or None

    def lineage(self, owner):
        """The class itself, then what it inherits from, nearest first."""
        if owner not in self.lines:
            queue = [owner]
            seen = {}
            while queue:
                current = queue.pop(0)
                if current in seen:
                    continue
                seen[current] = True
                queue += [self.named(current, b) for b in self.bases.get(current, [])]
            self.lines[owner] = tuple(seen)
        return self.lines[owner]

    def declared(self, owner, name):
        """Where `name` is declared on a class or module, with its type."""
        for current in self.lineage(owner):
            if current + "." + name in self.types:
                return self.types[current + "." + name], current
        return None

    def variable(self, scope, name):
        """A name visible as a value: a local, a module global or, in Java, a field."""
        places = [scope, self.module]
        if self.closures:
            # A function inside another sees what the outer one holds.
            while scope and scope != self.module:
                scope = scope.rpartition(".")[0]
                places.insert(-1, scope)
        for outer in filter(None, places):
            if outer + "." + name in self.types:
                return self.types[outer + "." + name], outer
        owner = self.java and self.enclosing(places[0])
        return self.declared(owner, name) if owner else None

    def closed(self, scope, module, name):
        """Whether a name is a value held in a function or in one around it."""
        self.module, self.closures, self.java = module, True, False
        return self.variable(scope, name) is not None

    def member(self, owner, name):
        for current in self.lineage(owner):
            found = self.follow(current + "." + name)
            if found in self.byq or found in self.returns:
                return found
        return owner + "." + name

    def head(self, scope, part, depth):
        if part in ("self", "cls", "this"):
            given = self.types.get(f"{scope}.{part}")
            if given and not self.java:
                return self.value_of(given, scope, depth + 1)
            return self.enclosing(scope)
        if part in ("super()", "super"):
            owner = self.enclosing(scope)
            parents = self.bases.get(owner, [])
            return self.named(owner, parents[0]) if parents else None
        if part.endswith("()"):
            return self.result(self.named(scope, part[:-2]), depth + 1)
        local = self.variable(scope, part)
        if local:
            # An untyped local still hides any class or import of the same name.
            return self.value_of(*local, depth + 1)
        found = self.named(scope, part)
        if found not in self.byq and found in self.types:
            # An object built in one module and imported into another.
            return self.value_of(self.types[found], found.rpartition(".")[0], depth + 1)
        return found

    def walk(self, scope, parts, depth):
        """The class of the value the dotted chain `parts` evaluates to."""
        if depth > MAX_DEPTH or not parts:
            return None
        current = self.head(scope, parts[0], depth)
        for part in parts[1:]:
            if not current:
                return None
            if part.endswith("()"):
                found = self.member(current, part[:-2])
                if (
                    self.java
                    and part[:-2] in UNWRAPPERS
                    and found not in self.byq
                    and found not in self.returns
                ):
                    continue
                current = self.result(found, depth + 1)
                continue
            declared = self.declared(current, part)
            current = (
                self.value_of(*declared, depth + 1)
                if declared
                else self.member(current, part)
            )
            if current in self.getters:
                current = self.result(current, depth + 1)
        return current

    def callee(self, scope, expression, depth):
        """The symbol a call expression such as self.repo.save names."""
        parts = expression.split(".")
        if len(parts) == 1:
            return self.named(scope, expression)
        owner = self.walk(scope, parts[:-1], depth + 1)
        return self.member(owner, parts[-1]) if owner else None

    def result(self, symbol, depth):
        """The class of what calling `symbol` gives back."""
        if not symbol or depth > MAX_DEPTH:
            return None
        # Django: Order.objects.filter(…).first() is an Order.
        owner, manager, query = symbol.partition(".objects.")
        if manager and owner in self.bases and query.rsplit(".", 1)[-1] in ROWS:
            return owner
        if symbol in self.returns:
            text = self.returns[symbol]
            if text == "{}":
                return symbol  # an object whose functions are recorded under it
            if text.startswith("{=}"):
                return self.held(symbol, text[3:])
            if unwrap(text) in ("Self", "typing.Self"):
                return symbol.rpartition(".")[0]
            return self.instance(text, symbol, depth + 1)
        node = self.byq.get(symbol)
        # A constructor, or a name outside the index, stands for itself.
        return symbol if not node or node.kind == "class" else None

    def instance(self, text, scope, depth):
        """The class of a value declared by an annotation or produced by a call."""
        text = unwrap(text)
        if not re.fullmatch(r"[\w.()]+", text):
            return None
        return self.result(self.callee(scope, text, depth + 1), depth + 1)

    def value_of(self, text, scope, depth):
        if not text or depth > MAX_DEPTH:
            return None
        if text[0] in "#^":
            return text[1:]
        if text[0] == "@":
            given = self.types.get(text[1:])
            return self.value_of(given, text[1:].rpartition(".")[0], depth + 1)
        if text[0] == "*" and ".objects." in text:
            return self.named(scope, text[1:].partition(".objects.")[0])
        if text[0] == "*":
            declared = self.annotation(scope, text[1:], depth + 1)
            return (
                self.instance(element(declared[0]), declared[1], depth + 1)
                if declared and element(declared[0])
                else None
            )
        if text.startswith("{=}"):
            return self.held(scope, text[3:])
        if text[0] == "=":
            return self.walk(scope, text[1:].split("."), depth + 1)
        return self.instance(text.lstrip("~"), scope, depth)

    def annotation(self, scope, expression, depth):
        """The declared type text of an expression, with the scope that reads it."""
        if depth > MAX_DEPTH:
            return None
        if expression.endswith("()"):
            found = self.callee(scope, expression[:-2], depth + 1)
            return (self.returns[found], found) if found in self.returns else None
        parts = expression.split(".")
        if len(parts) == 1:
            declared = self.variable(scope, expression)
        else:
            owner = self.walk(scope, parts[:-1], depth + 1)
            declared = self.declared(owner, parts[-1]) if owner else None
        if not declared or not declared[0]:
            return None
        text, where = declared
        if text[0] == "=":
            return self.annotation(where, text[1:], depth + 1)
        if not element(text):
            # Recorded as the call that made it: read what that call returns.
            found = self.callee(where, text.lstrip("~"), depth + 1)
            if found in self.returns:
                return self.returns[found], found
        return text, where
