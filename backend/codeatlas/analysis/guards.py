"""Edits to what protects a project: who may do something, what is refused, and what
happens when something fails.

Two versions of a function are read, not run. A difference that is found here is there
in the text; that the rest is unchanged does not prove that it behaves the same.
"""

import ast
import re
from collections import Counter

from .rules import rules_in

# Names that code uses to ask who somebody is and what they may do.
ACCESS = re.compile(
    r"""\b\w*(?:
        login_required | (?:require|check|verify|ensure|has|assert)_?(?:[a-z]+_)?
        (?:login|auth|admin|role|user|owner|permission|scope|access|token)s?\b
        | permission | authori[sz]e | authenticat | is_?(?:admin|staff|superuser|owner)
        | current_?user | csrf | preauthorize | rolesallowed | secured
        | only_?(?:owner|admin|role)
    )\w*""",
    re.IGNORECASE | re.VERBOSE,
)
CATCHES = {"catch", "rescue"}


def asked(text):
    """The checks of who may come in, each as often as it is there."""
    return Counter(ACCESS.findall(text))


def handlers(node):
    """What a Python function catches, and whether it then does nothing."""
    found = []
    for at in ast.walk(node):
        if isinstance(at, ast.ExceptHandler):
            name = ast.unparse(at.type) if at.type else "every error"
            idle = all(
                isinstance(s, (ast.Pass, ast.Continue))
                or isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                for s in at.body
            )
            found.append((name, idle))
    return found


def named(items):
    items = list(items)
    return ", ".join(items[:3]) + (" and more" if len(items) > 3 else "")


def checks(old_g, new_g, old, new, same):
    """How the cases that a function refuses differ."""

    def refusals(g, node):
        try:
            return {r.when: r for r in rules_in(g, node) if r.kind == "refusal"}
        except (SyntaxError, ValueError, RecursionError):
            return {}

    # Under its new name a check is still the same check.
    was = {same(w) for w in refusals(old_g, old)}
    now = refusals(new_g, new)
    gone = sorted(w for w in was if w not in now)
    come = [w for w in now if w not in was]
    if len(gone) == len(come) == 1:
        yield f"Refused when {gone[0]}, and now when {come[0]}"
        return
    if gone:
        yield f"No longer refuses when {named(gone)}"
    if come:
        yield f"Now also refuses when {named(come)}"


def guards(old_g, new_g, old, new, texts, same, trees=None):
    """The differences as (kind, sentence). `texts` are both versions without their
    comments, `same` reads the old one with the names of now, and `trees` are their
    syntax trees where there are any."""
    before, after = asked(same(texts[0])), asked(texts[1])
    if gone := before - after:
        yield "access", f"No longer asks for {named(gone)}, which limits who may use it"
    if come := after - before:
        yield "access", f"Now asks for {named(come)}, which limits who may use it"
    for said in checks(old_g, new_g, old, new, same):
        yield "checks", said
    if trees:
        was, now = map(handlers, trees)
        caught = Counter(name for name, _ in was)
        still = Counter(name for name, _ in now)
        if gone := caught - still:
            yield "handling", f"No longer handles {named(gone)}"
        if come := still - caught:
            yield "handling", f"Now handles {named(come)}"
        hidden = Counter(n for n, idle in now if idle)
        if hidden := hidden - Counter(n for n, idle in was if idle):
            yield "handling", f"Now hides {named(hidden)}: nothing is done about it"
    else:
        was, now = (sum(t.split().count(w) for w in CATCHES) for t in texts)
        if was > now:
            yield "handling", "Handles fewer errors than before"
        elif now > was:
            yield "handling", "Handles more errors than before"
