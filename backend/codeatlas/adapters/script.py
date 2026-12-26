"""TypeScript and JavaScript adapter: modules, components, routes, data and requests.

Imports are left as `import:<address>`, because a file on its own does not say
which file an address leads to. `indexing/modules.py` fills them in afterwards.
"""

import re
from collections import defaultdict
from pathlib import PurePosixPath

from ..models import symbol
from .sql import table_access
from .syntax import errors, field, inside, last_line, line, named, text, tree

SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
LANG = "ts"
FUNCTIONS = {
    "arrow_function",
    "function_expression",
    "function_declaration",
    "generator_function",
    "generator_function_declaration",
    "method_definition",
}
CLASSES = {"class_declaration", "abstract_class_declaration", "class"}
UNPARTED = re.compile(
    r"(?<=[\])>\w])((?:[ \t]*(?://[^\n]*)?\n|[ \t]*/\*.*?\*/)+[ \t]+)"
    r"(?=<\s*(?:const\s+)?\w+(?:\s+extends\b|\s*[,>=]))",
    re.S,
)
# Ways to write a value that leave it as it is: (x) as T, x satisfies T, x!
WRITTEN_AS = {
    "parenthesized_expression",
    "as_expression",
    "satisfies_expression",
    "non_null_expression",
}
BRANCHES = {
    "if_statement",
    "for_statement",
    "for_in_statement",
    "while_statement",
    "do_statement",
    "switch_case",
    "catch_clause",
    "ternary_expression",
}
WRAPPERS = re.compile(
    r"(?:React\.)?(useCallback|memo|forwardRef|observer|debounce|throttle|cache|once"
    r"|memoize|catchAsync|asyncHandler|createAsyncThunk|wrap\w*|with[A-Z]\w*"
    r"|create|createStore|createWithEqualityFn|defineStore|persist|devtools|immer"
    r"|subscribeWithSelector)(\(\))?$"
)
# The language and the browser themselves, rather than something depended on.
GLOBALS = set(
    """Array ArrayBuffer Atomics BigInt Boolean Buffer DataView Date Error Function Infinity
    Intl JSON Map Math NaN Number Object Promise Proxy RangeError Reflect RegExp Set String
    Symbol SyntaxError TypeError URL URLSearchParams Uint8Array WeakMap WeakSet alert atob
    btoa clearInterval clearTimeout confirm console decodeURIComponent document
    encodeURIComponent exports globalThis history isFinite isNaN localStorage location module
    navigator parseFloat parseInt performance process queueMicrotask
    requestAnimationFrame cancelAnimationFrame sessionStorage setImmediate setInterval
    setTimeout structuredClone window AbortController Blob File FileReader FormData Headers
    Image IntersectionObserver MutationObserver Request ResizeObserver Response TextDecoder
    TextEncoder WebSocket Worker crypto undefined getComputedStyle matchMedia DOMParser
    XMLSerializer TextDecoderStream TextEncoderStream BroadcastChannel EventSource
    Notification MessageChannel requestIdleCallback cancelIdleCallback Event CustomEvent
    KeyboardEvent MouseEvent PointerEvent PerformanceObserver ReadableStream
    WritableStream TransformStream SharedArrayBuffer XMLHttpRequest WeakRef Path2D
    OffscreenCanvas ImageData createImageBitmap getSelection scrollTo postMessage
    Element HTMLElement HTMLCanvasElement Node NodeList Audio Option print
    encodeURI decodeURI escape unescape eval await""".split()
)
# Methods every string, list, map or promise has.
VALUE_METHODS = set(
    """at catch charAt charCodeAt concat endsWith entries every fill filter finally find
    findIndex findLast flat flatMap forEach get has includes indexOf join keys lastIndexOf
    localeCompare map match matchAll normalize padEnd padStart pop push reduce reduceRight
    repeat replace replaceAll reverse search set shift slice some sort splice split
    startsWith substring then toFixed toISOString toLocaleDateString toLocaleString
    toLocaleTimeString toLowerCase toString toUpperCase trim trimEnd trimStart unshift
    values add clear delete getTime test exec json text blob preventDefault
    stopPropagation addEventListener removeEventListener postMessage terminate""".split()
)
VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "all"}
SERVERS = re.compile(r"^(app|router|server|fastify|\w+(Router|App|Routes))$")
SERVER_MAKERS = re.compile(
    r"^(express|fastify|Fastify|Router|express\.Router|Hono|Koa|KoaRouter|Elysia|Polka"
    r"|OpenAPIHono|FindMyWay|restify\.createServer)$"
)
CLIENTS = re.compile(r"^(axios|ky|got|superagent|needle|\$|jQuery|\$http|http|https)$")
TESTS = {"it", "test", "specify", "fit", "xit"}
SUITES = {"describe", "context", "suite", "fdescribe"}
TEST_TOOLS = {"expect", "jest", "vi", "cy", "assert", "sinon", "waitFor", "page"}
HOOKS = {"beforeEach", "beforeAll", "before", "afterEach", "afterAll", "after"}
NEST = {"Get", "Post", "Put", "Patch", "Delete", "All", "Head", "Options"}
READS = set(
    """find findOne findById findAll findMany findUnique findFirst findUniqueOrThrow
    findFirstOrThrow findByPk findAndCountAll findAndCount findOneBy findBy count
    countDocuments estimatedDocumentCount aggregate groupBy distinct exists""".split()
)
WRITES = set(
    """create createMany createManyAndReturn insertMany insertOne bulkCreate bulkWrite save
    insert update updateOne updateMany updateManyAndReturn upsert replaceOne destroy
    deleteOne deleteMany remove softDelete findByIdAndUpdate findByIdAndDelete
    findOneAndUpdate findOneAndDelete findOneAndReplace findOrCreate truncate increment
    decrement""".split()
) | {"delete"}
PRISMA_ONLY = {m for m in READS | WRITES if re.search(r"Many|Unique|First|upsert", m)}
ROWS_READ = {
    "select",
    "get",
    "getDocs",
    "find",
    "findOne",
    "onSnapshot",
    "first",
    "pluck",
}
ROWS_WRITTEN = {
    "insert",
    "update",
    "upsert",
    "delete",
    "del",
    "add",
    "set",
    "insertOne",
    "insertMany",
    "updateOne",
    "updateMany",
    "deleteOne",
    "deleteMany",
    "replaceOne",
}
WEB3 = re.compile(r"\b(ethers|viem|wagmi|web3|hardhat|@truffle|starknet)\b")
MINIFIED = re.compile(
    r"[.\-]min\.\w+$|\.bundle\.\w+$|(^|/)(jquery|bootstrap)[\w.-]*\.js$"
)


# Methods and functions that React, Angular, Next.js or the language call by name.
LIFECYCLE = set(
    """render componentDidMount componentDidUpdate componentWillUnmount componentDidCatch
    shouldComponentUpdate getSnapshotBeforeUpdate getDerivedStateFromProps
    getDerivedStateFromError ngOnInit ngOnDestroy ngOnChanges ngAfterViewInit
    ngAfterContentInit ngDoCheck connectedCallback disconnectedCallback
    attributeChangedCallback adoptedCallback getServerSideProps getStaticProps
    getStaticPaths getInitialProps generateMetadata generateStaticParams onModuleInit
    onModuleDestroy onApplicationBootstrap toString toJSON valueOf setup teardown""".split()
)


def builtin(written, resolved):
    """Whether an unknown call is only the language, the browser or a hook's value."""
    head = written.split(".")[0].removesuffix("()")
    if head in GLOBALS or head == "fetch":
        return True
    root = resolved.split(".")[0].removesuffix("()")
    if "." not in written:
        return False
    last = written.rsplit(".", 1)[-1]
    # A method of something held here, such as a list, an event or a React ref.
    return root != head and (
        last in VALUE_METHODS or root in GLOBALS or resolved.startswith("react.use")
    )


def name_of(path):
    """The name a file is known by: its address, without suffix or loose dots."""
    stem = str(PurePosixPath(path).with_suffix(""))
    return stem.replace(".", "_")


def generated(path, source):
    """Built or minified files, which nobody edits."""
    if path.endswith(".d.ts") or MINIFIED.search(path.lower()):
        return True
    lines = source.count("\n") + 1
    return len(source) > 5000 and len(source) / lines > 300


def string(node):
    """The text of a string, with {} where a template puts a value."""
    if not node:
        return None
    if node.type == "string":
        return "".join(text(c) for c in node.named_children)
    if node.type == "template_string":
        parts = [
            "{}" if c.type == "template_substitution" else text(c)
            for c in node.children
            if c.type != "`"
        ]
        return "".join(parts)
    if node.type == "binary_expression" and text(field(node, "operator")) == "+":
        sides = [string(field(node, side)) for side in ("left", "right")]
        if any(s is not None for s in sides):
            return "".join("{}" if s is None else s for s in sides)
    return None


def chain(node):
    """`a.b().c` for a call chain, without arguments; None for anything else."""
    if node is None:
        return None
    if node.type in ("identifier", "property_identifier", "type_identifier"):
        return text(node)
    if node.type == "this":
        return "self"
    if node.type == "super":
        return "super()"
    if node.type in (
        "member_expression",
        "nested_type_identifier",
        "nested_identifier",
    ):
        parts = named(node)
        head = chain(field(node, "object") or parts[0])
        return head and head + "." + text(field(node, "property") or parts[-1])
    if node.type == "call_expression":
        head = chain(field(node, "function"))
        return head and head + "()"
    if node.type == "new_expression":
        head = chain(field(node, "constructor"))
        return head and head + "()"
    if node.type in (
        "await_expression",
        "parenthesized_expression",
        "non_null_expression",
        "as_expression",
        "satisfies_expression",
    ):
        parts = named(node)
        return chain(parts[0]) if parts else None
    return None


def declared(node):
    """The class a type annotation stands for, written the way inference reads it."""
    if node is None:
        return ""
    if node.type == "type_annotation":
        parts = named(node)
        return declared(parts[0]) if parts else ""
    if node.type in ("type_identifier", "identifier", "nested_type_identifier"):
        return text(node)
    if node.type == "union_type":
        choices = [declared(c) for c in named(node)]
        choices = [c for c in choices if c]
        return choices[0] if len(choices) == 1 else ""
    if node.type == "array_type":
        inner = declared(named(node)[0]) if named(node) else ""
        return f"list[{inner}]" if inner else ""
    if node.type == "generic_type":
        name = text(field(node, "name") or named(node)[0])
        given = named(node, "type_arguments")
        first = named(given[0])[:1] if given else []
        if name == "ReturnType" and first and first[0].type == "type_query":
            return text(first[0]).removeprefix("typeof").strip() + "()"
        inner = declared(first[0]) if first else ""
        if name in ("Promise", "Readonly", "Partial", "Required", "Awaited", "Ref"):
            return inner
        if name in ("Array", "ReadonlyArray", "Set", "Iterable"):
            return f"list[{inner}]" if inner else ""
        return f"{name}[{inner}]" if inner else name
    return ""


def web_path(path):
    """The address of a Next.js file, from the folders it is in."""
    parts = [p for p in path.split("/") if p and not re.fullmatch(r"\(.*\)|@.*", p)]
    parts = [re.sub(r"\[+(?:\.\.\.)?([\w-]+)\]+", r"{\1}", p) for p in parts]
    return "/" + "/".join(parts)


class Reader:
    def __init__(self, path, source, layer):
        self.path = path
        self.source = source
        self.mod = name_of(path)
        self.lines = source.splitlines()
        self.nodes = []
        self.refs = []
        self.aliases = {}
        self.types = {}
        self.returns = {}
        self.bases = {}
        self.tables = {}
        self.stars = []
        # Routers put under an address, and which router each route is on.
        self.mounts = []
        self.routes = []
        self.taken = set()
        self.servers = set()
        self.exported = {}
        # Names that hold a value inside a function, which hide outer functions.
        self.locals = defaultdict(set)
        self.taken_names = {}
        self.shared = set()  # objects whose functions are already recorded
        self.hints = {}  # which contract a name stands for
        self.stored = set()
        self.outlines = []
        self.passed = set()
        self.web3 = bool(WEB3.search(source))
        jsx = path.endswith((".tsx", ".jsx"))
        self.layer = layer(path)
        if self.layer == "domain" and jsx:
            self.layer = "api"  # what the person using the app sees
        self.test = self.layer == "test"
        self.root = self.add("module", self.mod, "", 1, max(1, len(self.lines)))
        self.root.name = PurePosixPath(path).stem

    # Building -----------------------------------------------------------------

    def add(self, kind, q, parent, start, end, name="", **more):
        if q in self.taken:
            q += "~" + str(start)
        while q in self.taken:
            q += "'"
        self.taken.add(q)
        node = symbol(
            kind,
            LANG,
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

    def ref(self, scope, kind, target, node):
        self.refs.append([scope.qualname, kind, target, line(node)])

    def function(self, name, node, scope, kind="function", at=None, **more):
        """Record a function and read its body; `at` is where its text begins."""
        at = at or node
        child = self.add(
            kind,
            scope.qualname + "." + re.sub(r"\W+", "_", name),
            scope.id,
            line(at),
            last_line(node),
            name=name,
            **more,
        )
        child.metrics.complexity = 1 + sum(
            1
            for n in inside(node, BRANCHES | {"binary_expression"})
            if n.type != "binary_expression"
            or text(field(n, "operator")) in ("&&", "||", "??")
        )
        q = child.qualname
        gives = declared(field(node, "return_type"))
        if gives:
            self.returns[q] = gives
        self.parameters(node, child, scope if kind == "method" else None)
        body = field(node, "body")
        for n in inside(body, {"variable_declarator"}, FUNCTIONS) if body else []:
            # An effect can use a name that is only declared further down.
            if field(n, "name").type.endswith("pattern") and field(n, "value"):
                self.pattern(field(n, "name"), child)
                self.taken_from(field(n, "name"), field(n, "value"), child)
        if body:
            given = self.given_object(body, child)
            if given is not None:
                self.shared.add(given.id)
            self.walk(body, child)
            if given is not None:
                self.returns[q] = "{}"
                self.members(given, child, "")
        return child

    def given_object(self, body, child):
        """The {save, load} a function returns, which is asked for them by name."""
        given = [body]
        if body.type == "statement_block":
            given = [
                named(r)[0]
                for r in inside(body, {"return_statement"}, FUNCTIONS | CLASSES)
                if named(r)
            ]
        for value in given:
            context = self.context(value)
            if context:
                self.returns[child.qualname] = "{=}" + context
                return None
            found = self.literal(value)
            if found is not None:
                return found
        return None

    def literal(self, value):
        """The object a value is, also as useMemo(() => ({…}))."""
        for _ in range(4):
            if value is None or value.type == "object":
                return value
            if value.type in ("parenthesized_expression", "as_expression"):
                value = next(iter(named(value)), None)
            elif value.type == "satisfies_expression":
                value = named(value)[0]
            elif value.type == "call_expression":
                called = chain(field(value, "function")) or ""
                args = named(field(value, "arguments") or value)
                if not re.search(r"\b(useMemo|freeze|reactive)$", called) or not args:
                    return None
                value = args[0]
                if value.type in FUNCTIONS:
                    value = field(value, "body")
            else:
                return None
        return None

    def context(self, value):
        """AuthContext, for useContext(AuthContext)."""
        if value.type != "call_expression":
            return ""
        called = chain(field(value, "function")) or ""
        args = named(field(value, "arguments") or value)
        if re.search(r"\b(useContext|inject|use)$", called) and args:
            return (args[0].type == "identifier" and text(args[0])) or ""
        return ""

    def where(self, scope, name):
        """The full name of something visible here, or "" for a plain value."""
        head = name.split(".")[0]
        q = scope.qualname
        while q.startswith(self.mod):
            if q + "." + name in self.taken or q + "." + head in self.taken:
                return q + "." + name
            if q + "." + head in self.aliases:
                return q + "." + name
            if head in self.locals.get(q, ()):
                return ""
            if q == self.mod:
                break
            q = q.rpartition(".")[0]
        return self.mod + "." + name  # declared further down

    def parameters(self, node, child, cls):
        listed = field(node, "parameters")
        single = field(node, "parameter")
        for p in named(listed) if listed else [single] if single else []:
            pattern = field(p, "pattern") or p
            usual = field(p, "value")
            if pattern.type == "assignment_pattern":
                usual = field(pattern, "right")
                pattern = field(pattern, "left")
            if usual is not None:
                self.walk(usual, child)
            kind = declared(field(p, "type"))
            if pattern.type == "identifier":
                self.types[child.qualname + "." + text(pattern)] = kind
                self.locals[child.qualname].add(text(pattern))
                if cls and any(
                    c.type == "accessibility_modifier" or c.type == "readonly"
                    for c in p.children
                ):
                    # constructor(private users: UserService) is a field as well.
                    self.types[cls.qualname + "." + text(pattern)] = kind
            else:
                self.pattern(pattern, child)

    def pattern(self, node, scope):
        """The names a destructuring brings in."""
        for n in inside(
            node, {"shorthand_property_identifier_pattern", "identifier"}, FUNCTIONS
        ):
            if n.parent.type == "pair_pattern" and field(n.parent, "key") == n:
                continue
            self.locals[scope.qualname].add(text(n))
            self.types.setdefault(scope.qualname + "." + text(n), "")

    def lazily(self, label, value, scope):
        """const Map = lazy(() => import("./Map")), also with .then(m => m.Name)."""
        called = chain(value) or ""
        if not re.fullmatch(
            r"(React\.)?lazy\(\)|dynamic\(\)|loadable\(\)|\w*[lL]azy\w*\(\)", called
        ):
            return False
        for n in inside(value, {"call_expression"}):
            if field(n, "function").type == "import":
                given = named(field(n, "arguments"))
                source = string(given[0]) if given else None
                if source is None:
                    return False
                place = "import:" + source
                after = re.search(
                    r"default\s*:\s*\w+\.(\w+)|=>\s*\w+\.(\w+)", text(value)
                )
                name = after and (after[1] or after[2]) or "default"
                self.aliases[scope.qualname + "." + label] = place + "#" + name
                self.ref(scope, "IMPORTS", place, n)
                return True
        return False

    def taken_from(self, pattern, value, scope):
        """const {save, load: get} = useOrders() names what useOrders returns."""
        source = chain(value)
        if not source or pattern.type != "object_pattern":
            return
        for one in named(pattern):
            if one.type == "shorthand_property_identifier_pattern":
                key = local = text(one)
            elif (
                one.type == "pair_pattern" and field(one, "value").type == "identifier"
            ):
                key, local = text(field(one, "key")), text(field(one, "value"))
            else:
                continue
            source = self.context(value) or source
            self.taken_names[scope.qualname + "." + local] = source + "." + key
            if scope is self.root and "()" not in source:
                self.aliases[self.mod + "." + local] = f"{self.mod}.{source}.{key}"

    # Imports and exports --------------------------------------------------------

    def imported(self, node, scope):
        source = string(field(node, "source"))
        if source is None:
            return
        only_types = any(c.type == "type" for c in node.children)
        place = "import:" + source
        clause = named(node, "import_clause")
        if not only_types:
            self.ref(scope, "IMPORTS", place, node)
        for item in clause[0].named_children if clause else []:
            if item.type == "identifier":
                self.aliases[self.mod + "." + text(item)] = place + "#default"
            elif item.type == "namespace_import":
                self.aliases[self.mod + "." + text(named(item)[0])] = place
            elif item.type == "named_imports":
                for one in named(item, "import_specifier"):
                    name = text(field(one, "name"))
                    local = text(field(one, "alias")) or name
                    self.aliases[self.mod + "." + local] = place + "#" + name

    def required(self, name, value, scope):
        """const x = require("./x"), also with a destructuring."""
        call = value
        member = ""
        if value.type == "member_expression":
            call, member = field(value, "object"), text(field(value, "property"))
        if call.type in ("await_expression", "parenthesized_expression") and named(
            call
        ):
            call = named(call)[0]
        if call.type != "call_expression":
            return False
        callee = field(call, "function")
        if text(callee) != "require" and callee.type != "import":
            return False
        given = field(call, "arguments")
        source = string(named(given)[0]) if named(given) else None
        if source is None:
            return False
        place = "import:" + source
        self.ref(scope, "IMPORTS", place, value)
        prefix = scope.qualname + "."
        if name.type == "identifier":
            self.aliases[prefix + text(name)] = place + ("#" + member if member else "")
            return True
        for one in named(name):
            if one.type == "shorthand_property_identifier_pattern":
                self.aliases[prefix + text(one)] = place + "#" + text(one)
            elif (
                one.type == "pair_pattern" and field(one, "value").type == "identifier"
            ):
                key = text(field(one, "key"))
                self.aliases[prefix + text(field(one, "value"))] = place + "#" + key
        return True

    def export(self, node, scope):
        source = string(field(node, "source"))
        decorators = named(node, "decorator")
        if source is not None:
            place = "import:" + source
            self.ref(scope, "IMPORTS", place, node)
            clause = named(node, "export_clause", "namespace_export")
            if not clause:
                self.stars.append(place)
            elif clause[0].type == "namespace_export":
                self.aliases[self.mod + "." + text(named(clause[0])[0])] = place
            else:
                for one in named(clause[0], "export_specifier"):
                    name = text(field(one, "name"))
                    local = text(field(one, "alias")) or name
                    self.aliases[self.mod + "." + local] = place + "#" + name
            return
        default = any(c.type == "default" for c in node.children)
        declaration = field(node, "declaration")
        value = field(node, "value")
        if declaration:
            before = len(self.nodes)
            self.walk(declaration, scope, decorators)
            if default and len(self.nodes) > before:
                self.exports("default", self.nodes[before].qualname)
            for made in self.nodes[before:]:
                if made.parent_id == scope.id:
                    self.exported[made.name] = made
            return
        if value:
            self.default(value, scope)
        for clause in named(node, "export_clause"):
            for one in named(clause, "export_specifier"):
                name = text(field(one, "name"))
                local = text(field(one, "alias")) or name
                if local != name:
                    self.exports(local, self.mod + "." + name)

    def exports(self, name, q):
        if self.mod + "." + name != q:
            self.aliases[self.mod + "." + name] = q

    def default(self, value, scope):
        """export default …, or module.exports = …"""
        value = self.unwrap(value)
        if value.type in FUNCTIONS:
            name = text(field(value, "name")) or self.root.name
            made = self.function(name, value, scope)
            self.exports("default", made.qualname)
            self.exported["default"] = made
        elif value.type in CLASSES:
            made = self.declare_class(value, scope, [], self.root.name)
            self.exports("default", made.qualname)
        elif value.type == "object":
            self.members(value, scope, "default")
        elif value.type == "new_expression" and chain(value):
            # export default new OrderService()
            self.types[self.mod + ".default"] = chain(value).removesuffix("()")
            self.walk(value, scope)
        elif chain(value):
            target = chain(value)
            if not target.endswith("()"):
                self.exports("default", self.mod + "." + target)
            self.walk(value, scope)
        else:
            self.walk(value, scope)

    def unwrap(self, value):
        """The function inside memo(…), forwardRef(…) and the like."""
        for _ in range(3):
            while value.type in WRITTEN_AS and named(value):
                value = named(value)[0]
            if value.type != "call_expression":
                break
            callee = chain(field(value, "function")) or ""
            given = named(field(value, "arguments") or value)
            wrapped = next(
                (
                    a
                    for a in given
                    if a.type in FUNCTIONS or a.type == "call_expression"
                ),
                None,
            )
            if not wrapped or not WRAPPERS.match(callee):
                break
            value = wrapped
        return value

    def members(self, node, scope, name, prefix=""):
        """The functions of an object written out in place: api.get, handlers.save."""
        prefix = prefix or ".".join(filter(None, [scope.qualname, name]))
        self.shared.add(node.id)

        def same(key, target):
            found = self.where(scope, target)
            if found and found != prefix + "." + key:
                self.aliases.setdefault(prefix + "." + key, found)

        for item in named(node):
            value = item
            key = text(field(item, "name") or field(item, "key")).strip("'\"")
            if item.type == "pair":
                value = self.unwrap(field(item, "value"))
            elif item.type == "shorthand_property_identifier":
                same(text(item), text(item))
                self.pass_on(item, scope)
                continue
            elif item.type == "spread_element":
                self.walk(item, scope)
                continue
            fits = re.fullmatch(r"[\w$-]+", key)
            if value.type in FUNCTIONS and fits:
                owner = scope.model_copy(update={"qualname": prefix})
                made = self.function(key, value, owner, at=item)
                made.parent_id = scope.id
            elif value.type == "object" and fits:
                self.members(value, scope, name + "." + key, prefix + "." + key)
            else:
                target = chain(value)
                if fits and target and "()" not in target:
                    same(key, target)
                self.walk(value, scope)

    def provided(self, shown, value, scope):
        """<AuthContext.Provider value={{login}}> is what useContext gives back."""
        prefix = self.mod + "." + shown.removesuffix(".Provider")
        while value is not None and value.type == "jsx_expression":
            value = next(iter(named(value)), None)
        found = self.literal(value)
        if found is not None:
            self.members(found, scope, "", prefix)
        elif value is not None and value.type == "identifier":
            held = scope.qualname + "." + text(value) + "."
            for q in [*self.taken, *self.aliases]:
                if q.startswith(held):
                    self.aliases.setdefault(prefix + "." + q[len(held) :], q)

    # Classes --------------------------------------------------------------------

    def declare_class(self, node, scope, decorators, fallback=""):
        name = text(field(node, "name")) or fallback or "Anonymous"
        start = decorators[0] if decorators else node
        own = named(node, "decorator")
        decorators = [*decorators, *own]
        child = self.add(
            "class",
            scope.qualname + "." + name,
            scope.id,
            line(node),
            last_line(node),
            name=name,
        )
        q = child.qualname
        above = []
        for heritage in named(node, "class_heritage"):
            clauses = named(heritage, "extends_clause", "implements_clause")
            for clause in clauses or [heritage]:
                values = (
                    [field(clause, "value")]
                    if field(clause, "value")
                    else named(clause)
                )
                for value in values:
                    if value and value.type == "generic_type":
                        value = field(value, "name")
                    if value and chain(value):
                        above.append(chain(value).removesuffix("()"))
                    elif value and value.type == "call_expression":
                        self.walk(value, scope)
        self.bases[q] = above
        for parent in above:
            self.ref(child, "INHERITS", parent, node)
        base = ""
        for dec in decorators:
            called = named(dec)[0] if named(dec) else None
            what = (chain(called) or "").removesuffix("()")
            given = field(called, "arguments") if called else None
            first = named(given)[0] if given and named(given) else None
            if what == "Controller":
                base = (self.route_text(first) or "").strip("/")
                self.layer_of(child, "api")
            elif what == "Injectable":
                self.layer_of(child, "service")
            elif what in ("Entity", "Table"):
                self.tables[q] = self.table_name(first) or name
                self.ref(child, "MAPS_TO", "table:" + self.tables[q], start)
            elif what == "Schema":
                self.tables[q] = name
            elif what:
                self.ref(child, "MAYBE_CALLS", what, dec)
        if "Model" in {a.rsplit(".", 1)[-1] for a in above} and q not in self.tables:
            self.tables[q] = name
        waiting = []
        for item in named(field(node, "body")):
            if item.type == "decorator":
                waiting.append(item)
                continue
            held = [*waiting, *named(item, "decorator")]
            waiting = []
            if item.type == "method_definition":
                self.method(item, child, held, base)
            elif item.type in ("public_field_definition", "field_definition"):
                label = text(field(item, "name") or field(item, "property"))
                value = field(item, "value")
                kind = declared(field(item, "type"))
                if kind:
                    self.types[q + "." + label] = kind
                elif value and value.type == "new_expression":
                    self.types[q + "." + label] = (
                        chain(field(value, "constructor")) or ""
                    )
                if value:
                    value = self.unwrap(value)
                    if value.type in FUNCTIONS:
                        self.function(label, value, child, "method", at=item)
                    else:
                        self.walk(value, child)
            elif item.type in ("abstract_method_signature", "method_signature"):
                made = self.add(
                    "method",
                    q + "." + text(field(item, "name")),
                    child.id,
                    line(item),
                    last_line(item),
                    name=text(field(item, "name")),
                )
                self.outlines.append(made.qualname)
                gives = declared(field(item, "return_type"))
                if gives:
                    self.returns[made.qualname] = gives
            elif item.type == "class_static_block":
                self.walk(item, child)
        return child

    def method(self, item, cls, decorators, base):
        name = text(field(item, "name")).strip("'\"[]")
        made = self.function(name, item, cls, "method")
        if name != made.name:
            made.name = name
        for dec in decorators:
            called = named(dec)[0] if named(dec) else None
            what = (chain(called) or "").removesuffix("()")
            given = field(called, "arguments") if called else None
            if what in NEST:
                first = named(given)[0] if given and named(given) else None
                rest = (self.route_text(first) or "").strip("/")
                address = "/" + "/".join(filter(None, [base, rest]))
                verb = "ANY" if what == "All" else what.upper()
                self.endpoint(f"{verb} {address}", made.qualname, dec, cls, item)
            elif what in ("Cron", "Interval", "OnEvent", "Process", "MessagePattern"):
                made.is_entry_point = True
            elif what:
                self.ref(made, "MAYBE_CALLS", what, dec)

    def layer_of(self, node, name):
        if not self.test:
            node.layer = name
            self.layer = name

    def route_text(self, node):
        if node is None:
            return None
        if node.type == "object":
            for pair in named(node, "pair"):
                if text(field(pair, "key")) == "path":
                    return string(field(pair, "value"))
        if node.type == "array" and named(node):
            return string(named(node)[0])
        return string(node)

    def table_name(self, node):
        if node is None:
            return ""
        if node.type == "object":
            for pair in named(node, "pair"):
                if text(field(pair, "key")) in ("name", "tableName"):
                    return string(field(pair, "value")) or ""
            return ""
        return string(node) or ""

    # Statements -----------------------------------------------------------------

    def walk(self, node, scope, decorators=()):
        kind = node.type
        if kind == "import_statement":
            return self.imported(node, scope)
        if kind == "export_statement":
            return self.export(node, scope)
        if kind in ("function_declaration", "generator_function_declaration"):
            return self.function(text(field(node, "name")), node, scope)
        if kind in CLASSES:
            return self.declare_class(node, scope, list(decorators))
        if kind == "interface_declaration":
            return self.interface(node, scope)
        if kind in ("lexical_declaration", "variable_declaration"):
            for item in named(node, "variable_declarator"):
                self.variable(item, scope, node)
            return None
        if kind == "jsx_closing_element":
            return None
        if kind == "internal_module" and scope is self.root and field(node, "name"):
            # namespace util { … }: its names are kept as names of the file.
            self.aliases.setdefault(
                self.mod + "." + text(field(node, "name")), self.mod
            )
        if kind == "type_alias_declaration":
            made = declared(field(node, "value"))
            if made.endswith("()"):
                # type Cart = ReturnType<typeof useCart>
                self.aliases[self.mod + "." + text(field(node, "name"))] = (
                    self.mod + "." + made[:-2]
                )
            return None
        if kind in ("type_annotation", "type_arguments", "type_parameters"):
            return None
        if kind in ("identifier", "shorthand_property_identifier"):
            return self.pass_on(node, scope)
        if kind == "member_expression" and "()" not in (chain(node) or "()"):
            return self.pass_on(node, scope)
        if node.id in self.shared:
            return None
        if kind == "assignment_expression":
            return self.assignment(node, scope)
        if kind == "call_expression":
            return self.call(node, scope)
        if kind == "new_expression":
            made = chain(field(node, "constructor"))
            if made and made not in self.globals and "()" not in made:
                self.ref(scope, "CALLS", made, node)
        if kind in ("jsx_opening_element", "jsx_self_closing_element"):
            return self.element(node, scope)
        if kind in ("string", "template_string"):
            self.sql(node, scope)
        if kind == "object":
            self.contract_call(node, scope)
            self.route_object(node, scope)
        if kind == "catch_clause" and field(node, "parameter"):
            self.pattern(field(node, "parameter"), scope)
        if kind == "for_in_statement" and field(node, "left"):
            left = field(node, "left")
            if left.type == "identifier":
                self.locals[scope.qualname].add(text(left))
            else:
                self.pattern(left, scope)
        if kind in FUNCTIONS:
            # Without a name of its own it is part of the code around it.
            self.nameless(node, scope)
            return None
        for child in node.named_children:
            self.walk(child, scope)
        return None

    def nameless(self, node, scope):
        hidden = self.locals[scope.qualname]
        kept = set(hidden)
        listed = field(node, "parameters") or field(node, "parameter")
        if listed and scope is not self.root:
            for n in inside(listed, {"identifier"}, {"type_annotation"}):
                hidden.add(text(n))
        elif listed and listed.type == "identifier":
            hidden.add(text(listed))
        body = field(node, "body")
        if body:
            self.walk(body, scope)
        self.locals[scope.qualname] = kept | (
            hidden - kept if scope is self.root else set()
        )

    def interface(self, node, scope):
        """Interfaces with methods stand for the classes that implement them."""
        body = field(node, "body")
        signatures = named(body, "method_signature") if body else []
        if not signatures:
            return
        name = text(field(node, "name"))
        child = self.add(
            "class",
            scope.qualname + "." + name,
            scope.id,
            line(node),
            last_line(node),
            name=name,
        )
        self.bases[child.qualname] = []
        for item in signatures:
            made = self.add(
                "method",
                child.qualname + "." + text(field(item, "name")),
                child.id,
                line(item),
                last_line(item),
                name=text(field(item, "name")),
            )
            self.outlines.append(made.qualname)
            gives = declared(field(item, "return_type"))
            if gives:
                self.returns[made.qualname] = gives

    def variable(self, item, scope, statement):
        name, value = field(item, "name"), field(item, "value")
        q = scope.qualname
        kind = declared(field(item, "type"))
        if not value:
            if name.type == "identifier":
                self.types[q + "." + text(name)] = kind
                self.locals[q].add(text(name))
            return
        if self.required(name, value, scope):
            return
        if name.type != "identifier":
            self.pattern(name, scope)
            self.taken_from(name, value, scope)
            self.walk(value, scope)
            return
        label = text(name)
        if self.lazily(label, value, scope):
            return
        inner = self.unwrap(value)
        if inner.type in FUNCTIONS:
            made = self.function(label, inner, scope, at=statement)
            if inner is not value:
                self.arguments(value, scope, skip=inner)
            if scope is self.root and re.fullmatch(r"handler|lambdaHandler", label):
                made.is_entry_point = True
            return
        if inner.type in CLASSES:
            self.declare_class(inner, scope, [], label)
            return
        found = self.literal(inner)
        if found is not None:
            self.members(found, scope, label)
            if scope is self.root and label.isupper():
                self.constant(label, statement, scope)
            return
        self.locals[q].add(label)
        self.hint(label, value)
        called = value
        while called.type in (
            "await_expression",
            "parenthesized_expression",
            "as_expression",
        ):
            called = named(called)[0]
        how = ""
        if called.type == "new_expression":
            how = chain(field(called, "constructor")) or ""
            if SERVER_MAKERS.match(how):
                self.servers.add(label)
        elif called.type == "call_expression" and self.context(called):
            how = "{=}" + self.context(called)
        elif called.type == "call_expression":
            made = field(called, "function")
            how = chain(made) or ""
            self.picked(label, how, called, scope)
            if SERVER_MAKERS.match(how):
                self.servers.add(label)
            self.table_made(label, how, called, scope)
        elif chain(called):
            how = "=" + chain(called)
            fixed = statement.children and statement.children[0].type == "const"
            if scope is self.root and fixed and "()" not in how:
                # const text = ZodString.create; is a second name for the function.
                self.exports(label, self.mod + "." + chain(called))
        self.types[q + "." + label] = kind or how
        if how.endswith("createSlice"):
            for pair in inside(value, {"pair"}, FUNCTIONS):
                body = field(pair, "value")
                if text(field(pair, "key")) == "reducers" and body.type == "object":
                    self.members(body, scope, label + ".actions")
        if scope is self.root and re.fullmatch(r"[A-Z][A-Z0-9_]*", label):
            self.constant(label, statement, scope)
        self.walk(value, scope)

    def picked(self, label, how, call, scope):
        """const add = useCart((s) => s.add), as stores are read."""
        given = named(field(call, "arguments") or call)
        if how and given and given[0].type == "arrow_function":
            body = chain(field(given[0], "body")) or ""
            param = text(field(given[0], "parameter")) or text(
                field(given[0], "parameters")
            ).strip("()")
            head, _, rest = body.partition(".")
            if rest and head == param.split(":")[0].strip() and "()" not in rest:
                self.taken_names[scope.qualname + "." + label] = f"{how}.{rest}"

    def constant(self, label, node, scope):
        self.add(
            "constant",
            scope.qualname + "." + label,
            scope.id,
            line(node),
            last_line(node),
            name=label,
        )

    def table_made(self, label, how, call, scope):
        """Tables declared by calling a library: pgTable, mongoose.model, define."""
        given = named(field(call, "arguments") or call)
        name = string(given[0]) if given else None
        last = how.rsplit(".", 1)[-1]
        if name and re.fullmatch(
            r"(pg|mysql|sqlite|singlestore)Table|model|define", last
        ):
            if last != "define" or "sequelize" in how.lower():
                self.tables[scope.qualname + "." + label] = name

    def assignment(self, node, scope):
        left, right = field(node, "left"), field(node, "right")
        target = chain(left) or ""
        value = self.unwrap(right)
        found = re.fullmatch(r"(?:module\.)?exports(?:\.(\w+))?", target)
        if found and scope is self.root:
            if not found[1]:
                return self.common(value, scope)
            if value.type in FUNCTIONS:
                made = self.function(found[1], value, scope, at=node)
                self.exported[found[1]] = made
                if re.fullmatch(r"handler|lambdaHandler", found[1]):
                    made.is_entry_point = True
                return None
            if chain(value) and chain(value) != found[1]:
                self.exports(found[1], self.mod + "." + chain(value))
        elif target.startswith("self."):
            owner = scope.qualname
            while owner and owner not in self.bases:
                owner = owner.rpartition(".")[0]
            if owner and target.count(".") == 1:
                label = target[5:]
                if value.type in FUNCTIONS:
                    cls = next(n for n in self.nodes if n.qualname == owner)
                    self.function(label, value, cls, "method", at=node)
                    return None
                how = chain(value) or ""
                if value.type == "identifier":
                    how = self.types.get(scope.qualname + "." + how, "")
                elif value.type == "new_expression":
                    how = how.removesuffix("()")
                elif value.type == "call_expression":
                    how = how.removesuffix("()")
                else:
                    how = ""
                if how:
                    self.types.setdefault(owner + "." + label, how)
        elif re.search(r"\.on[a-z]+$", target) and value.type in FUNCTIONS:
            # reader.onload = () => … is run by the browser, as part of this code.
            self.walk(left, scope)
            return self.nameless(value, scope)
        elif "." in target and value.type in FUNCTIONS and "()" not in target:
            # Foo.prototype.bar = function () {…}
            made = target.replace(".prototype", "")
            owner = scope.model_copy(
                update={"qualname": scope.qualname + "." + made.rpartition(".")[0]}
            )
            child = self.function(made.rpartition(".")[2], value, owner, at=node)
            child.parent_id = scope.id
            return None
        if left.type == "identifier":
            self.hint(text(left), right)
            kept = scope.qualname + "." + text(left)
            if self.types.get(kept, "?") == "" or self.types.get(kept, "")[:1] == "=":
                # let run = save; run = send; run() calls what was given last.
                self.types[kept] = "=" + chain(value) if chain(value) else ""
        self.walk(left, scope)
        self.walk(right, scope)
        return None

    def common(self, value, scope):
        """module.exports = {a, b} makes each name importable; so does one value."""
        if value.type == "object":
            for item in named(value):
                if item.type == "shorthand_property_identifier":
                    continue  # already a name of this module
                key = text(field(item, "key") or field(item, "name"))
                inner = (
                    self.unwrap(field(item, "value")) if item.type == "pair" else item
                )
                if inner.type in FUNCTIONS:
                    self.exported[key] = self.function(key, inner, scope, at=item)
                elif chain(inner) and chain(inner) != key:
                    self.exports(key, self.mod + "." + chain(inner))
                else:
                    self.walk(inner, scope)
            return
        self.default(value, scope)

    # Calls ----------------------------------------------------------------------

    def hides(self, scope, name):
        """Whether a name is a value here, so an outer function of it is not meant."""
        q = scope.qualname
        while q and len(q) > len(self.mod):
            if q + "." + name in self.taken or q + "." + name in self.aliases:
                return False
            if name in self.locals.get(q, ()):
                return True
            q = q.rpartition(".")[0]
        return name in self.locals.get(self.mod, ()) and (
            self.mod + "." + name not in self.taken
            and self.mod + "." + name not in self.aliases
        )

    def pass_on(self, value, scope):
        """A function handed over by name may be run by whoever receives it."""
        name = chain(value) or (
            text(value) if value.type == "shorthand_property_identifier" else None
        )
        if not name or "()" in name or name.split(".")[0] in self.globals:
            return
        if "." not in name:
            name = self.origin(scope, name) or name
            if "." not in name and self.hides(scope, name):
                return
        if (scope.qualname, name) not in self.passed:
            self.passed.add((scope.qualname, name))
            self.ref(scope, "PASSES", name, value)

    def origin(self, scope, name):
        """What a name was taken from: login, of const {login} = useAuth()."""
        q = scope.qualname
        while q.startswith(self.mod):
            if q + "." + name in self.taken_names:
                return self.taken_names[q + "." + name]
            if q == self.mod or q + "." + name in self.taken:
                break
            q = q.rpartition(".")[0]
        return ""

    def arguments(self, node, scope, skip=None):
        for a in named(field(node, "arguments") or node):
            if skip is not None and (
                a == skip or a.start_byte <= skip.start_byte < a.end_byte
            ):
                continue
            self.walk(a, scope)

    def call(self, node, scope):
        callee = field(node, "function")
        given = named(field(node, "arguments") or node)
        if callee.type == "import":
            source = string(given[0]) if given else None
            if source:
                self.ref(scope, "IMPORTS", "import:" + source, node)
            return None
        target = chain(callee)
        head = (target or "").split(".")[0].removesuffix("()")
        last = (target or "").rsplit(".", 1)[-1]
        if self.test and self.test_block(target, given, node, scope):
            return None
        if callee.type == "super":
            for a in given:
                self.walk(a, scope)
            return None
        if callee.type == "member_expression":
            obj = field(callee, "object")
            if self.route(node, scope, obj, last, given):
                return None
            self.request(node, scope, target, obj, last, given)
            self.data(node, scope, target, obj, last, given)
            if "()" in (chain(obj) or "()"):
                self.walk(obj, scope)
        elif callee.type == "identifier":
            self.request(node, scope, target, None, target, given)
            self.rows(node, scope, target, given)
        elif callee.type == "subscript_expression" and chain(field(callee, "object")):
            # turns[key]() may run any function the object holds.
            held = chain(field(callee, "object"))
            wanted = (string(field(callee, "index")) or "").replace("{}", "*")
            if wanted.strip("*"):
                self.ref(scope, "NAMED", f"{held}.{wanted}", node)
            elif held != "self":
                self.ref(scope, "ANY_OF", held, node)
        elif callee.type in FUNCTIONS or not target:
            self.walk(callee, scope)
        if scope is self.root and self.starts(target, given):
            self.root.is_entry_point = True
        if target and node.id not in self.stored:
            self.record(target, head, last, callee, node, scope)
        if (
            field(node, "arguments")
            and field(node, "arguments").type == "template_string"
        ):
            # sql`select …` hands the text to a function.
            self.sql(field(node, "arguments"), scope)
        if self.web3 and callee.type == "member_expression":
            self.contract_method(target, last, node, scope)
        self.arguments(node, scope)
        return None

    def record(self, target, head, last, callee, node, scope):
        if head in self.globals or head in ("fetch", "require"):
            return
        if callee.type == "identifier":
            source = self.origin(scope, target)
            if source:
                self.ref(scope, "MAYBE_CALLS", source, node)
            # A function it was given is linked from where it was handed over.
            elif not self.hides(scope, target):
                self.ref(scope, "CALLS", target, node)
            elif re.fullmatch(r"=[\w.$]+", kept := self.typed(scope, target)):
                # const run = order.save; run() calls what the name was given.
                self.ref(scope, "MAYBE_CALLS", kept[1:], node)
            return
        known = self.mod + "." + head in self.aliases or head in ("self", "super")
        typed = self.typed(scope, head)
        if (
            not typed
            and not known
            and (last in VALUE_METHODS or self.hides(scope, head))
        ):
            self.ref(scope, "MAYBE_CALLS", target, node)
            return
        self.ref(scope, "CALLS", target, node)

    def typed(self, scope, name):
        q = scope.qualname
        while q.startswith(self.mod):
            if q + "." + name in self.types:
                return self.types[q + "." + name]
            q = q.rpartition(".")[0]
        return ""

    def starts(self, target, given):
        """Whether a call at the top of a file starts the program."""
        if not target:
            return False
        first, last = target.split(".")[0], target.rsplit(".", 1)[-1]
        return (
            last == "listen"
            or first.removesuffix("()") in ("main", "bootstrap")
            or last in ("render", "hydrateRoot", "mount")
            and re.match(r"(ReactDOM|createRoot|createApp|hydrateRoot|root\b)", target)
            is not None
        )

    def test_block(self, target, given, node, scope):
        what = (target or "").split(".")[0].removesuffix("()")
        if what not in TESTS | SUITES | HOOKS or not given:
            return False
        body = next((a for a in reversed(given) if a.type in FUNCTIONS), None)
        if not body:
            return False
        if what in SUITES:
            self.walk(field(body, "body"), scope)
            return True
        if what in HOOKS:
            made = self.add(
                "function",
                f"{scope.qualname}.{what}~{line(node)}",
                scope.id,
                line(node),
                last_line(node),
                name=what,
            )
        else:
            made = self.add(
                "function",
                f"{scope.qualname}.it~{line(node)}",
                scope.id,
                line(node),
                last_line(node),
                name=(string(given[0]) or "test")[:90],
            )
        self.walk(field(body, "body"), made)
        return True

    # Web ------------------------------------------------------------------------

    def endpoint(self, label, handler, node, scope, whole=None):
        layer = "test" if self.test else "api"
        made = self.add(
            "endpoint",
            label,
            scope.id,
            line(node),
            last_line(whole or node),
            is_entry_point=True,
            layer=layer,
        )
        made.name = label
        self.refs.append([made.qualname, "ROUTES_TO", handler, line(node)])
        return made

    def is_server(self, obj):
        name = chain(obj) or ""
        name = name.removeprefix("self.")
        return name in self.servers or bool(SERVERS.match(name))

    def route(self, node, scope, obj, verb, given):
        """app.get("/orders", check, handler), and app.use("/api", router)."""
        # router.route("/x").get(a).post(b)
        if verb in VERBS and obj.type == "call_expression":
            top = obj
            while top.type == "call_expression":
                inner = field(top, "function")
                if inner.type != "member_expression":
                    return False
                if text(field(inner, "property")) == "route":
                    break
                top = field(inner, "object")
            else:
                return False
            args = named(field(top, "arguments"))
            if not self.is_server(field(field(top, "function"), "object")) or not args:
                return False
            address = string(args[0])
            if address is None or not given:
                return False
            self.walk(obj, scope)
            on = chain(field(field(top, "function"), "object"))
            self.handle(f"{verb.upper()} {address}", given, node, scope, on)
            return True
        if not given or not self.is_server(obj):
            return False
        address = string(given[0])
        on = chain(obj)
        if verb == "use":
            routers = given[1:] if address is not None else given
            for r in routers:
                name = chain(r)
                if r.type == "call_expression" and name and name.startswith("require"):
                    source = string(named(field(r, "arguments"))[0])
                    if source:
                        self.ref(scope, "IMPORTS", "import:" + source, r)
                        self.mounts.append([address or "", "import:" + source, on])
                elif name and "()" not in name:
                    self.mounts.append([address or "", self.mod + "." + name, on])
                    self.pass_on(r, scope)
                else:
                    self.walk(r, scope)
            return True
        if verb not in VERBS or address is None or len(given) < 2:
            return False
        if not address.startswith(("/", "*", "{}")) and address:
            return False
        last = given[-1]
        if last.type in ("object", "string", "number", "template_string"):
            return False
        label = "ANY" if verb == "all" else verb.upper()
        self.handle(f"{label} {address or '/'}", given[1:], node, scope, on)
        return True

    def handle(self, label, handlers, node, scope, server):
        """Tie an address to the function that answers it, and to its checks."""
        listed = []
        for h in handlers:
            listed += named(h) if h.type == "array" else [h]
        main = self.unwrap(listed[-1])
        if main.type in FUNCTIONS:
            made = self.function(
                label, main, scope, layer="test" if self.test else "api"
            )
            made.name = label.split(" ", 1)[-1] + " handler"
            target = made.qualname
        else:
            target = (chain(main) or text(main)[:60]).removesuffix("()")
            target = self.where(scope, target) or target
            if not chain(main) or "()" in chain(main):
                self.walk(main, scope)
        ep = self.endpoint(label, target, node, scope, node)
        self.routes.append([ep.qualname, server])
        for check in listed[:-1]:
            name = chain(check)
            if check.type in FUNCTIONS:
                self.walk(check, scope)
            elif name:
                # What stands before the handler can turn the request away.
                name = name.removesuffix("()")
                name = self.where(scope, name) or name
                self.refs.append([ep.qualname, "MAYBE_CALLS", name, line(check)])

    def request(self, node, scope, target, obj, last, given):
        """fetch("/api/orders", {method: "POST"}) and what other clients write."""
        if not given:
            return
        options = next((a for a in given if a.type == "object"), None)
        verb = ""
        address = string(given[0])
        if obj is None:
            if last not in (
                "fetch",
                "axios",
                "ofetch",
                "$fetch",
                "ky",
                "got",
                "request",
            ):
                if not re.search(r"[fF]etch|[rR]equest", last or ""):
                    return
                if address is None or not address.lstrip("{}").startswith("/"):
                    return
        else:
            name = chain(obj) or ""
            short = name.rsplit(".", 1)[-1]
            if last in ("request", "ajax") and CLIENTS.match(short):
                pass
            elif last.lower() in VERBS - {"all"} and last in (
                last.lower(),
                last.upper(),
            ):
                verb = last.upper()
                if address is None or not re.match(r"(\{\})?/|https?://", address):
                    return
            elif last == "fetch":
                pass
            else:
                return
        method = ""
        if options:
            for pair in named(options, "pair"):
                key = text(field(pair, "key"))
                if key in ("method", "type"):
                    method = string(field(pair, "value")) or ""
                if key == "url" and address is None:
                    address = string(field(pair, "value"))
        if address is None:
            return
        verb = verb or method.upper() or "GET"
        host = re.match(r"(?:https?|wss?)://([^/{}\s:]+)", address)
        if host and not re.match(r"(localhost|127\.|0\.0\.0\.0)", host[1]):
            self.ref(scope, "HTTP_CALLS", "host:" + host[1], node)
            return
        place = re.sub(r"^(?:https?://[^/{}]+|(?:\{\})+)", "", address)
        # "/orders" + query goes on with what is asked, not with another folder.
        place = re.sub(r"(?<=\w)\{\}$", "", place.partition("?")[0])
        if place.startswith("/"):
            self.ref(scope, "REQUESTS", f"{verb} {place}", node)

    def element(self, node, scope):
        """<Row onSave={save} /> draws Row and hands save to it."""
        name = field(node, "name")
        shown = chain(name) if name else None
        provides = shown and re.search(r"(Context|\.Provider)$", shown)
        values = {}
        for attribute in named(node, "jsx_attribute"):
            parts = named(attribute)
            key = text(parts[0])
            value = parts[1] if len(parts) > 1 else None
            if value is not None:
                values[key] = value
            if value is not None and not (key == "value" and provides):
                self.walk(value, scope)
        if provides and "value" in values:
            self.provided(shown, values["value"], scope)
        for other in named(node, "jsx_expression"):
            self.walk(other, scope)
        if shown == "Route" and "path" in values:
            drawn = (
                values.get("element")
                or values.get("component")
                or values.get("Component")
            )
            self.page(values["path"], drawn, node, scope)
        if shown and (shown[0].isupper() or "." in shown):
            if not self.hides(scope, shown.split(".")[0]):
                self.ref(scope, "CALLS", shown, node)

    def page(self, address, drawn, node, scope):
        if address is not None and address.type == "jsx_expression" and named(address):
            address = named(address)[0]
        place = string(address)
        if place is None or drawn is None:
            return
        if drawn.type in ("jsx_opening_element", "jsx_self_closing_element"):
            found = drawn
        else:
            # The page is the innermost of <Suspense><Layout><Orders /></Layout>….
            found = None
            for one in inside(
                drawn, {"jsx_opening_element", "jsx_self_closing_element"}
            ):
                found = one
                if one.type == "jsx_self_closing_element":
                    break
        name = chain(field(found, "name")) if found else None
        if not name and drawn.type == "jsx_expression" and named(drawn):
            name = chain(named(drawn)[0])
        elif not name:
            name = chain(drawn)
        if name:
            label = "PAGE /" + place.strip("/")
            self.endpoint(label, self.where(scope, name) or name, node, scope)

    def route_object(self, node, scope):
        """{path: "/orders", element: <Orders />} as React Router takes it."""
        values = {text(field(p, "key")): field(p, "value") for p in named(node, "pair")}
        drawn = values.get("element") or values.get("Component")
        if (
            "path" in values
            and drawn is not None
            and string(values["path"]) is not None
        ):
            self.page(values["path"], drawn, node, scope)

    def framework(self):
        """Files that a framework or tool runs because of their name."""
        name = PurePosixPath(self.path).name
        special = (
            re.search(r"(^|/)app/", self.path)
            and re.match(
                r"(layout|template|loading|error|global-error|not-found|default|sitemap"
                r"|robots|manifest|opengraph-image|icon)\.\w+$",
                name,
            )
            or re.search(r"(^|/)pages/_\w+\.\w+$", self.path)
            or re.match(r"(middleware|instrumentation|proxy)\.\w+$", name)
            or re.search(r"\.config\.\w+$|^(gulpfile|Gruntfile)\.", name)
            or re.search(r"\.stories\.\w+$", name)
        )
        if not special:
            return
        self.root.is_entry_point = True
        for label in ("default", "middleware", "proxy", "register"):
            q = self.aliases.get(self.mod + "." + label, self.mod + "." + label)
            for n in self.nodes:
                if n.qualname == q and n.kind == "function":
                    n.is_entry_point = True

    def next_routes(self):
        """Next.js serves files by the folder they are in."""
        found = re.search(r"(?:^|/)app/((?:.*/)?)(route|page)\.\w+$", self.path)
        if found:
            place = web_path(found[1])
            if found[2] == "page":
                wanted = [("PAGE", "default")]
            else:
                verbs = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
                wanted = [(v, v) for v in verbs]
        else:
            found = re.search(r"(?:^|/)pages/(api/.*)\.\w+$", self.path)
            page = re.search(r"(?:^|/)pages/(?!_)(.*)\.(?:tsx|jsx|js)$", self.path)
            if found:
                place = web_path(found[1].removesuffix("/index").removesuffix("index"))
                wanted = [("ANY", "default")]
            elif page and re.search(r"from ['\"]next/", self.source):
                place = web_path(page[1].removesuffix("/index").removesuffix("index"))
                wanted = [("PAGE", "default")]
            else:
                return
        for verb, name in wanted:
            q = self.aliases.get(self.mod + "." + name, self.mod + "." + name)
            made = next((n for n in self.nodes if n.qualname == q), None)
            if not made:
                continue
            ep = self.add(
                "endpoint",
                f"{verb} {place}",
                self.root.id,
                made.start_line,
                made.end_line,
                is_entry_point=True,
                layer="test" if self.test else "api",
            )
            ep.name = f"{verb} {place}"
            self.refs.append([ep.qualname, "ROUTES_TO", q, made.start_line])

    # Data -----------------------------------------------------------------------

    def sql(self, node, scope):
        said = string(node) or ""
        if re.match(
            r"\s*(?:select|insert|update|delete|with)\b.*\b\w+", said, re.I | re.S
        ):
            if re.search(r"\b(from|into|set|join)\b", said, re.I):
                for access, table in table_access(said.replace("{}", "?")):
                    if table != "?":
                        self.ref(scope, access, "table:" + table, node)

    def data(self, node, scope, target, obj, last, given):
        """Reads and writes through Prisma, Drizzle, Mongoose, TypeORM and others."""
        kind = "READ" if last in READS else "WRITE" if last in WRITES else ""
        # prisma.order.create(…), db.query.orders.findMany(…)
        found = re.fullmatch(
            r"(?:self\.)?(\w+)(?:\.query)?\.(\w+)\.\w+",
            (target or "").removesuffix("()"),
        )
        if kind and found and "()" not in target:
            if re.search(r"prisma", found[1], re.I) or last in PRISMA_ONLY:
                name = found[2][0].upper() + found[2][1:]
                self.ref(scope, kind + "S", "table:" + name, node)
                self.stored.add(node.id)
                return
            self.ref(scope, "ROWS_" + kind, target.rpartition(".")[0], node)
        if kind and obj.type in ("identifier", "member_expression"):
            name = chain(obj)
            owner = scope.qualname
            held = ""
            while owner and not held:
                held = self.types.get(owner + "." + name.removeprefix("self."), "")
                owner = owner.rpartition(".")[0]
            entity = re.fullmatch(r"\w*Repository\[(\w+)\]|Model\[(\w+)\]", held)
            if entity:
                self.ref(scope, "DATA_" + kind, entity[1] or entity[2], node)
            elif name and name.split(".")[0] not in self.globals:
                self.ref(scope, "DATA_" + kind, name, node)
        if last == "save" and obj.type == "identifier":
            made = self.types.get(scope.qualname + "." + text(obj), "")
            if made and made[0] not in "=":
                self.ref(scope, "DATA_WRITE", made, node)
        # getRepository(Order).find()
        if kind and obj.type == "call_expression":
            inner = chain(field(obj, "function")) or ""
            args = named(field(obj, "arguments") or obj)
            if inner.endswith("getRepository") and args and chain(args[0]):
                self.ref(scope, "DATA_" + kind, chain(args[0]), node)
        # db.insert(orders), db.select().from(orders)
        if last in ("insert", "update", "delete", "from", "innerJoin", "leftJoin"):
            if given and given[0].type in ("identifier", "member_expression"):
                read = last in ("from", "innerJoin", "leftJoin")
                name = chain(given[0])
                if name:
                    self.ref(scope, "DATA_READ" if read else "DATA_WRITE", name, node)
        self.rows(node, scope, target, given)

    def rows(self, node, scope, target, given):
        """supabase.from("orders").insert(…), knex("orders"), collection(db, "x")."""
        last = (target or "").rsplit(".", 1)[-1]
        first = string(given[0]) if given else None
        name = None
        if last in ("from", "collection") and first and re.fullmatch(r"[\w.-]+", first):
            name = first
        elif last in ("collection", "doc") and len(given) > 1:
            second = string(given[1])
            if second and re.fullmatch(r"[\w./{}-]+", second):
                name = second.split("/")[0]
        elif target in ("knex", "trx") and first and re.fullmatch(r"[\w.]+", first):
            name = first
        if not name or target in ("Array.from", "Buffer.from", "Object.from"):
            return
        write = False
        at = node
        while at.parent is not None and at.parent.type in (
            "member_expression",
            "call_expression",
            "arguments",
            "await_expression",
        ):
            at = at.parent
            if at.type == "member_expression":
                write = write or text(field(at, "property")) in ROWS_WRITTEN
            elif at.type == "call_expression":
                called = text(field(at, "function"))
                write = write or called in (
                    "addDoc",
                    "setDoc",
                    "updateDoc",
                    "deleteDoc",
                )
        self.ref(scope, "WRITES" if write else "READS", "table:" + name, node)

    # Smart contracts --------------------------------------------------------------

    def contract_call(self, node, scope):
        """{address, abi, functionName: "mint"} as wagmi and viem take it."""
        values = {text(field(p, "key")): field(p, "value") for p in named(node, "pair")}
        wanted = string(values.get("functionName"))
        if wanted and "{}" not in wanted:
            hint = " ".join(
                text(values[k]).rsplit(".", 1)[-1]
                for k in ("address", "abi")
                if k in values
            )
            self.ref(scope, "CONTRACT", f"{wanted} {hint}".strip(), node)

    def hint(self, label, value):
        """What names the contract in new Contract(TOKEN_ADDRESS, TOKEN_ABI, signer)."""
        if not self.web3:
            return
        said = []
        for n in [
            value,
            *inside(value, {"call_expression", "new_expression"}, FUNCTIONS),
        ]:
            if n.type not in ("call_expression", "new_expression"):
                continue
            made = chain(field(n, "function") or field(n, "constructor")) or ""
            first, last = made.split(".")[0].removesuffix("()"), made.rsplit(".", 1)[-1]
            if re.match(r"(getContract\w*|\w*Contract|deployContract|contract)$", last):
                for a in named(field(n, "arguments") or n):
                    said += re.findall(r"[A-Za-z]\w*", string(a) or chain(a) or "")[-1:]
            elif last in ("deploy", "connect", "attach", "deployed"):
                said += [self.hints.get(first, ""), first]
        if said:
            self.hints[label] = " ".join(filter(None, said))

    def contract_method(self, target, last, node, scope):
        """contract.mint(…) through ethers, web3 or Hardhat, by the method's name."""
        if not target or last in VALUE_METHODS or target.split(".")[0] in self.globals:
            return
        head = target.split(".")[0].removesuffix("()")
        self.ref(scope, "CONTRACT", f"{last} {head} {self.hints.get(head, '')}", node)


def own_names(root):
    """Names a file declares, which then mean that instead of the browser's own."""
    found = set()
    kinds = {
        "function_declaration",
        "variable_declarator",
        "class_declaration",
        "import_specifier",
        "import_clause",
    }
    for n in inside(root, kinds):
        name = field(n, "alias") or field(n, "name") or next(iter(named(n)), None)
        if name is not None and name.type in ("identifier", "type_identifier"):
            found.add(text(name))
    return found


def parse_as(path, source):
    suffix = PurePosixPath(path).suffix.lower()
    first = {".ts": "ts", ".mts": "ts", ".cts": "ts", ".tsx": "tsx"}.get(suffix, "js")
    root = tree(first, source)
    if first != "js" and root.has_error:
        # The grammar wants a mark between two signatures that each start with <.
        parted = UNPARTED.sub(r";\1", source)
        other = tree(first, parted) if parted != source else root
        if errors(other) < errors(root):
            return other
    if first == "js" and root.has_error:
        # Flow types, or TypeScript under another name.
        other = tree("tsx", source)
        if errors(other) < errors(root):
            return other
    return root


def parse(item):
    from ..indexing.engine import layer

    path, source = item
    if generated(path, source):
        source = ""
    root = parse_as(path, source)
    if root.type == "ERROR":
        raise SyntaxError("Invalid JavaScript or TypeScript syntax")
    reader = Reader(path, source, layer)
    reader.globals = GLOBALS | (TEST_TOOLS if reader.test else set())
    reader.globals -= own_names(root)
    for child in root.named_children:
        reader.walk(child, reader.root)
    reader.next_routes()
    reader.framework()
    if source.startswith("#!"):
        reader.root.is_entry_point = True
    return {
        "nodes": [n.model_dump() for n in reader.nodes],
        "refs": reader.refs,
        "aliases": reader.aliases,
        "bases": reader.bases,
        "tables": reader.tables,
        "types": reader.types,
        "returns": reader.returns,
        "stars": reader.stars,
        "mounts": reader.mounts,
        "routes": reader.routes,
        "outlines": reader.outlines,
    }
