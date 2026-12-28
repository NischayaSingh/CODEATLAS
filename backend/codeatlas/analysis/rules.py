"""Business rules, read from the conditions in the code that enforces them.

A rule is a check that turns a request away, a decision on a condition, or a
calculation. Each is found in one procedure at a time, in every language that the
statement reader supports.
"""

import re

from pydantic import BaseModel, Field

from ..views.business import humanize, question, refused
from ..views.statements import catches_all, statements

# Raised for programmers, or by the language, rather than for the person asking.
TECHNICAL = re.compile(
    r"\b(NotImplementedError|AssertionError|StopIteration|SystemExit|TypeError"
    r"|KeyboardInterrupt|UnsupportedOperationException|IllegalStateException)\b"
)
# Money and dates in Java are objects, so their sums are method calls.
SUM = re.compile(r"\.(multiply|divide|add|subtract|min|max|setScale|plus|minus)\(")
# Counting and slicing is how code works, not what the business decided.
PLUMBING = re.compile(
    r"""["'`]|\b(len|find|ord|range|enumerate|re|time)\s*[(.]|\bLENGTH OF\b|NUMVAL"""
    r"""|\b(ADD|SUBTRACT)\s+\d+\s+(TO|FROM)\b""",
    re.IGNORECASE,
)
ARITHMETIC = re.compile(
    r"[\w)%]\s*[*/]\s*[\w(]|[\w)]\s+[-+]\s+(?!1\b)[\w(]|\b(round|min|max|sum)\s*\("
)
LITERAL = re.compile(r"return\s+(true|false|-?[\d.]+|[\"'][^\"']{1,40}[\"']);?$", re.I)
COMPARISON = re.compile(r"^([^<>=!]+?)\s*(<=|>=|==|!=|<|>)\s*([^<>=!]+)$")
OPPOSITE = {"<=": ">", ">": "<=", ">=": "<", "<": ">=", "==": "!=", "!=": "=="}


class Rule(BaseModel):
    kind: str  # refusal, decision or calculation
    text: str  # what the code then does
    when: str = ""
    node: str
    name: str
    path: str
    line: int
    # Where the condition is tested, which may be above the outcome.
    checked: int
    # changed: in the code being changed. depends: decided after that code has run.
    # calls: enforced by code that the change calls.
    effect: str = "changed"
    tests: list[str] = Field(default_factory=list)


def negate(condition):
    simple = COMPARISON.match(condition)
    if simple and not re.search(r"\b(and|or)\b|&&|\|\|", condition):
        return f"{simple[1].strip()} {OPPOSITE[simple[2]]} {simple[3].strip()}"
    if re.match(r"not\s+[\w.()]+$", condition):
        return condition.partition(" ")[2]
    if re.match(r"![\w.()]+$", condition):
        return condition[1:]
    if re.match(r"[\w.()]+$", condition):
        return "not " + condition
    return f"not ({condition})"


# Java writes an exact number as a text: new BigDecimal("0.002").
EXACT = re.compile(
    r"new BigDecimal\(\"(-?[\d.]+)\"\)|BigDecimal\.valueOf\((-?[\d.]+)\)"
)


def calculation(text, lang):
    """The sum a statement works out, or an empty string."""
    text = " ".join(text.split()).rstrip(";")
    if lang == "java":
        text = EXACT.sub(lambda m: m[1] or m[2], text)
    if PLUMBING.search(text):
        return ""
    if lang == "cbl":
        return text.capitalize() if re.match(r"COMPUTE|MULTIPLY|DIVIDE", text) else ""
    value = re.sub(r"\[[^\]]*\]", "", text.partition("=")[2] or text)
    works = ARITHMETIC.search(value) or lang == "java" and SUM.search(value)
    if not works or not re.match(r"(return\b|[\w<>.%]+(\s+[\w.]+)?\s*[-+*/]?=)", text):
        return ""
    return re.sub(r"^(return|final)\s+", "", text)[:90]


def boundary(rule):
    """The values worth trying around a limit, when the condition has one."""
    parts = re.split(r"\band\b|\bor\b|&&|\|\|", rule.when, flags=re.I)
    if rule.when.endswith("…"):
        parts.pop()  # cut short, so its limit may be missing
    for part in parts:
        found = COMPARISON.match(part.strip())
        if (
            found
            and found[2] in ("<", ">", "<=", ">=")
            and part.count("(") == part.count(")")
        ):
            return (
                f"Try {found[1].strip()} at {found[3].strip()}, just below and "
                "just above."
            )
    return ""


def rules_in(g, node, own=False):
    """The rules one procedure applies; `own` adds its decisions and sums."""
    found = []

    def add(kind, text, when, item):
        found.append(
            Rule(
                kind=kind,
                text=text,
                when=when[0] if when else "",
                node=node.id,
                name=node.name,
                path=node.path,
                line=item.line,
                checked=when[1] if when else item.line,
            )
        )

    def walk(items, when):
        for item in items:
            text = item.text
            if item.kind == "if":
                condition = question(text, 160).removesuffix("?")
                outer = when[0] + " and " if when and when[2] else ""
                if re.match(r"(self\.)?request\.method\b", outer):
                    outer = ""
                yes = (outer + condition)[:160], item.line, not outer
                walk(item.branches[0][1], yes)
                if len(item.branches) > 1:
                    walk(item.branches[1][1], (negate(condition), item.line, False))
            elif item.kind == "switch":
                subject = question(text).removesuffix("?")
                bare = re.sub(r"^EVALUATE\s*", "", text, flags=re.I)
                for label, body in item.branches:
                    value = re.sub(r"^(WHEN|case)\b\s*", "", label, flags=re.I)
                    if catches_all(label):
                        said = "nothing else applies"
                    elif bare.strip().upper() == "TRUE":
                        said = value
                    else:
                        said = f"{subject} is {value}"
                    walk(body, (said[:160], item.line, False))
            elif item.kind == "try":
                for label, body in item.branches:
                    if label in ("try", "else", "finally"):
                        walk(body, when)
                    elif body:
                        name = humanize(label.split(".")[-1])
                        walk(body, (f"“{name}” is raised", body[0].line, False))
            elif item.branches:
                for _, body in item.branches:
                    walk(body, when)
            else:
                outcome = "" if TECHNICAL.search(text) else refused(item)
                if outcome:
                    # Without a condition it is how the code fails, not a rule.
                    if when:
                        said = outcome.strip(" :;.,")
                        said = said.capitalize() if said.isupper() else said
                        add("refusal", said, when, item)
                elif own and when and LITERAL.match(text):
                    add("decision", "Returns " + LITERAL.match(text)[1], when, item)
                elif own and calculation(text, node.lang):
                    add("calculation", calculation(text, node.lang), when, item)

    walk(statements(g, node), None)
    # One check may set a message and a flag; say it once.
    seen = set()
    result = []
    for rule in found:
        key = (rule.kind, rule.text, rule.when)
        if key not in seen:
            seen.add(key)
            result.append(rule)
    return result
