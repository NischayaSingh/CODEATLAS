"""Puts what the model said beside what the rules said, question by question.

This runs after the model has answered. Nothing of it is sent, and neither side is
changed by the other. That both say the same is no proof: they can be wrong together.
Only running the code tells. For edits that scripts/edit_accuracy.py ran, the outcome is
known, and each side is told whether it was right.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field

from ..accuracy import Known, Track, known, track
from .drafts import Place, Risk, after_answer
from .intel import is_entry, some
from .trust import MODEL, RULES, Preferred, count, preferred

# How many names or lines one side shows.
MOST = 3
FITS = "Which uses do not fit any more?"


class Side(BaseModel):
    """What one of the two says to a question."""

    # Empty if it says nothing about it.
    says: str = ""
    places: list[Place] = Field(default_factory=list)
    # Against what running the edit showed. Empty if nobody ran it.
    right: bool | None = None


class Question(BaseModel):
    asks: str
    model: Side
    rules: Side
    # agree, differ, part if the model names some of what the rules do, or only one of
    # them says something: model or rules
    verdict: Literal["agree", "differ", "part", "model", "rules"]
    why: str
    # What was seen when the edit was run.
    ran: str = ""


class Versus(BaseModel):
    questions: list[Question]
    # Uses that do not fit any more, by the rules. No answer of a model outweighs those.
    breaks: int = 0
    # Questions that both have an answer to, and how many of those answers match.
    both: int
    agree: int
    # Of the others, those where the model names some of the same and nothing else.
    part: int = 0
    known: Known | None = None
    track: Track | None = None
    # Whom to go by for this edit.
    prefer: Preferred | None = None
    # The risk with what the AI answered in it. Empty if that tells nothing new.
    risk: Risk | None = None


class Grade(BaseModel):
    """How one side did on an edit whose outcome is known."""

    # Whether anything behaves differently.
    verdict: bool | None
    # An input that shows it, and what happens to it before and after.
    outcome: bool | None = None
    found: list[str] = Field(default_factory=list)
    missed: list[str] = Field(default_factory=list)
    # Named as affected, though no input that was tried made a difference there.
    wrong: list[str] = Field(default_factory=list)
    # Findings that the run does not bear out.
    extra: int = 0


# Who is meant ----------------------------------------------------------------


def entries(g):
    """What people and other systems start, by id, with every name that it goes by."""
    answers = {e.src: e.dst for e in g.edges if e.kind == "ROUTES_TO"}
    found = {}
    for n in g.nodes.values():
        if is_entry(n) and n.kind not in ("file", "module"):
            to = g.nodes.get(answers.get(n.id, ""), n)
            found.setdefault(to.id, {to.name}).add(n.name)
    return found


def says_name(text, names):
    return any(
        re.search(rf"(?<![\w/]){re.escape(name)}(?![\w/{{])", text) for name in names
    )


def named(f):
    """Where a finding of the model says that its difference shows."""
    first = [f.call_path[0].caller] if f.call_path else []
    return " ; ".join([f.affected_workflow, *f.also_affected, *first])


def along(f):
    """Every function that a finding says feels the edit: also those on its way there.

    The model often names the button or the test at the end, and says by the path, which
    was checked, that the functions in between answer something else too.
    """
    return " ; ".join(
        [named(f), *(x for s in f.call_path for x in (s.caller, s.callee))]
    )


def holders(g, ids):
    """The classes and functions around some code, by name."""
    names = set()
    for i in ids:
        n = g.nodes.get(i)
        while n and (n := g.nodes.get(n.parent_id or "")):
            if n.kind in ("class", "function", "method"):
                names.add(n.name)
    return names


def reached(g, a):
    """The names of everything that the rules say an edit can reach."""
    names = {w.entry.name for w in a.workflows}
    names |= {t.place.name for f in a.files for t in f.symbols}
    names |= {c.name for c in a.changes if c.strength or c.status != "changed"}
    names |= {g.nodes[x.id].name for x in a.report.impact.affected if x.id in g.nodes}
    for aliases in entries(g).values():
        if aliases & names:
            names |= aliases
    return names


def silent(a):
    """Whether the rules take the edits for comments and layout only."""
    return all(e.quiet for e in a.edits) and not a.breaks


# Against what running it showed -----------------------------------------------


def told_apart(key, seen):
    """Which places that were tried a side names, and which it should have."""
    return {
        "found": sorted(seen & set(key.entries)),
        "missed": sorted(set(key.entries) - seen),
        "wrong": sorted(seen - set(key.entries)),
    }


def bears_out(key, f):
    """Whether the run shows what a finding predicts, by the words that it uses."""
    given = f"{f.trigger} {f.recommended_test.input}"
    return all(
        re.search(pattern, text, re.I)
        for pattern, text in (
            (key.when, given),
            (key.before, f.before),
            (key.after, f.after),
        )
    )


def edited(g, a):
    """The code in which the edits are, by name. The screen shows it, so nobody has to
    find it: whoever says that an edit changes something means it too."""
    changed = {c.id: c.name for c in a.changes if c.status != "added"}
    return {*changed.values()} | holders(g, changed)


def grade_model(g, d, key, itself=()):
    if d.status not in ("findings", "none"):
        # Not being able to tell is honest, and still no right answer.
        return Grade(verdict=False if d.status in ("rejected", "unclear") else None)
    names = entries(g)
    seen = set()
    for f in d.findings:
        for name in key.places:
            aliases = next((v for v in names.values() if name in v), {name})
            if says_name(along(f), aliases):
                seen.add(name)
    if d.findings:
        seen |= {*itself} & {*key.places}
    if not key.changes:
        return Grade(
            verdict=not d.findings, extra=len(d.findings), **told_apart(key, seen)
        )
    right = [f for f in d.findings if bears_out(key, f)]
    return Grade(
        verdict=bool(d.findings),
        outcome=bool(right),
        extra=len(d.findings) - len(right),
        **told_apart(key, seen),
    )


def grade_rules(g, a, key):
    quiet = silent(a)
    ids = {c.id for c in a.changes} | {x.id for x in a.report.impact.affected}
    seen = set() if quiet else (reached(g, a) | holders(g, ids)) & set(key.places)
    return Grade(verdict=quiet != key.changes, **told_apart(key, seen))


# Side by side ----------------------------------------------------------------


def sentence(text):
    text = text.strip().rstrip(".")
    # The name of a function is not a word that could begin with a capital.
    if re.match(r"[a-z]+(?:\s|$)", text):
        text = text[0].upper() + text[1:]
    return text and text + "."


def spots(found):
    """Where to look, for things that have a name, a file and a line."""
    return [
        Place(
            id=x.id,
            name=x.name,
            kind=x.kind,
            path=x.path,
            line=x.line,
            version=x.version,
        )
        for x in found[:MOST]
        if x.path
    ]


# How a model says that some code cannot be read.
HALTS = re.compile(
    r"syntax|pars(?:e|ed|er|ing)\b|indentation|unterminated|unclosed|unexpected token"
    r"|(?:not|n['’]t|never|fails? to) (?:be )?(?:load|import|compile|start)",
    re.I,
)


def running(a, d, unread):
    """Can code with a syntax error still run? A parser knows, and a model has to see."""
    e = unread[0]
    says = f"No. {sentence(e.text)}"
    held = [s for s in a.stopped if not s.late]
    if held:
        says += f" {count(len(held), 'other file')} cannot load without it."
    rules = Side(
        says=says,
        places=[
            Place(id=x.path, name=x.path, kind="", path=x.path, line=x.line)
            for x in unread[:MOST]
        ],
    )
    saw = next(
        (f for f in d.findings if HALTS.search(f"{f.change} {f.after}")),
        None,
    )
    if saw:
        model, verdict = Side(says="No. " + sentence(saw.after)), "agree"
        why = "Both noticed it. The AI was not told that a parser had found an error."
    else:
        model = Side(says="It does not say that the code cannot run.")
        verdict, why = "differ", "Go by the static analysis. A parser read the file."
    return Question(
        asks="Can this code still run?",
        model=model,
        rules=rules,
        verdict=verdict,
        why=why,
    )


def noticed(d):
    """What somebody sees of it, which only the model says."""
    f = d.findings[0]
    return Question(
        asks="For which input, and what happens to it?",
        model=Side(
            says=f"{sentence(f.trigger)} Before: {sentence(f.before)} "
            f"After: {sentence(f.after)}"
        ),
        rules=Side(),
        verdict="model",
        why="The static analysis finds the error and what cannot load. The AI says what "
        "somebody notices of it.",
    )


def whether(a, d):
    """Does anything behave differently at all?"""
    quiet = silent(a)
    changed = [c for c in a.changes if c.strength or c.status != "changed"]
    dead = [s.path for s in a.unloaded if not s.late]
    if quiet:
        rules = Side(says="No. Only comments or the layout changed.")
    elif a.breaks:
        # That something is gone needs no guess about results.
        says = f"Yes. {count(len(a.breaks), 'use')} of this code no longer "
        says += "fits." if len(a.breaks) == 1 else "fit."
        if dead:
            says += f" {some(dead)} cannot load any more."
        rules = Side(says=says, places=spots(changed))
    else:
        names = some(list(dict.fromkeys(c.name for c in changed))) or "the code"
        what = next((sentence(x.text) for c in changed for x in c.aspects), "")
        says = f"The code of {names} did. {what} Rules cannot tell if its result does."
        rules = Side(says=" ".join(says.split()), places=spots(changed))
    if d.findings:
        model = Side(says="Yes. " + sentence(d.findings[0].change))
    elif d.outside:
        model = Side(says="Not in this project. It speaks of a call that nobody makes.")
    elif d.status == "unclear":
        model = Side(says=f"It could not tell. {d.reason}".strip())
    else:
        model = Side(says=f"No. {d.reason}".strip())
    if d.status == "unclear":
        verdict = "rules"
        why = (
            "The model did not see enough to answer. That does not make the edit safe."
        )
    elif quiet != bool(d.findings):
        verdict, why = "agree", "Both say the same."
    elif quiet:
        verdict = "differ"
        why = "The rules see only comments and layout. Look at the lines that it cites."
    elif a.breaks:
        verdict = "differ"
        why = (
            "Go by the rules here. They looked up each use in the code, and the model "
            "says nothing that explains why those would still work."
        )
    else:
        verdict = "differ"
        why = (
            "The rules count every change of the code. The model followed the values "
            "and says that they come out the same."
        )
    return Question(
        asks="Does anything behave differently?",
        model=model,
        rules=rules,
        verdict=verdict,
        why=why,
    )


def outcome(a, d):
    """For which input, and what happens to it?"""
    f = d.findings[0]
    model = Side(
        says=f"{sentence(f.trigger)} Before: {sentence(f.before)} "
        f"After: {sentence(f.after)}"
    )
    if a.breaks:
        b = a.breaks[0]
        return Question(
            asks="For which input, and what happens to it?",
            model=model,
            rules=Side(
                says=f"For each one that gets to {b.by}: {sentence(b.text)}",
                places=[
                    Place(
                        id=b.caller,
                        name=b.by,
                        kind="",
                        path=b.path,
                        line=b.line,
                        version=b.version,
                    )
                ],
            ),
            # Whether both mean the same failure is for the reader to see.
            verdict="model",
            why="The rules know that these lines do not fit. The model says what "
            "somebody sees of it.",
        )
    return Question(
        asks="For which input, and what happens to it?",
        model=model,
        rules=Side(),
        verdict="model",
        why="Rules do not follow values, so there is nothing to compare this with.",
    )


def fitting(g, a, d):
    """Which uses do not fit any more?"""
    callers = {b.caller: b for b in a.breaks}
    text = " ".join(
        " ".join([named(f), f.change, f.after, *(s.caller for s in f.call_path)])
        for f in d.findings
    )
    lines = {(c.path, n) for f in d.findings for c in f.evidence for n in lines_of(c)}
    seen = [
        b
        for b in callers.values()
        if (b.path, b.line) in lines or says_name(text, {b.by})
    ]
    names = some(list(dict.fromkeys(b.by for b in callers.values())))
    rules = Side(
        says=f"{count(len(a.breaks), 'use')} in {names}.",
        places=[
            Place(
                id=b.caller,
                name=b.by,
                kind="",
                path=b.path,
                line=b.line,
                version=b.version,
            )
            for b in list(callers.values())[:MOST]
        ],
    )
    if not seen:
        model, verdict = Side(), "rules"
        why = "The model names none of them."
    else:
        said = some(list(dict.fromkeys(b.by for b in seen)))
        model = Side(says=f"It names {said}.")
        whole = len(seen) == len(callers)
        verdict = "agree" if whole else "part"
        why = (
            "Both name the same code."
            if whole
            else f"The model names {len(seen)} of the {len(callers)} places. The rules "
            "look up each one, so go by their list."
        )
    return Question(
        asks=FITS,
        model=model,
        rules=rules,
        verdict=verdict,
        why=why,
    )


def lines_of(c):
    return range(c.line, c.last + 1)


def where(g, a, d):
    """Where would somebody notice?"""
    all_of = entries(g)
    linked = reached(g, a)
    mine = {k: v for k, v in all_of.items() if v & linked}
    text = " ; ".join(map(named, d.findings))
    theirs = {k: v for k, v in all_of.items() if says_name(text, v)}

    def titles(found):
        # The address of a route says more than the function that answers it.
        return [max(names, key=lambda n: (" " in n, n)) for names in found.values()]

    rules = Side(
        says=f"{some(titles(mine))}."
        if mine
        else "No route, page, job or program is linked with this code."
    )
    told = list(dict.fromkeys(f.affected_workflow for f in d.findings))
    model = Side(says=sentence(some(titles(theirs) or told)))
    if not theirs:
        verdict = "model" if not mine else "differ"
        why = "What the model names is no route, page, job or program on the map."
    elif beyond := theirs.keys() - mine.keys():
        verdict = "differ"
        names = some(titles({k: theirs[k] for k in sorted(beyond)}))
        why = f"The map has no way from the edit to {names}."
    elif rest := mine.keys() - theirs.keys():
        verdict = "part"
        dead = {w.entry.name for w in a.workflows if w.unloaded}
        why = f"The rules name {len(rest)} more. " + (
            "What cannot load does not start either."
            if all(mine[k] & dead for k in rest)
            else "They list whatever is linked with the edit, also where nothing "
            "changes for anybody."
        )
    else:
        verdict, why = "agree", "Both name the same."
    return Question(
        asks="Where would somebody notice?",
        model=model,
        rules=rules,
        verdict=verdict,
        why=why,
    )


def testing(a, d):
    """Which test would show it?"""
    t = d.findings[0].recommended_test
    mine = [x.place for x in a.tests]
    listed = {x.name for x in [*mine, *a.report.tests]}
    dead = sum(bool(x.fails) for x in a.tests)
    says = f"{some([x.name for x in mine])}." if mine else "No test reaches the edit."
    if any(x.guess for x in a.tests):
        says += " That is a guess, as no test was found to reach the edit."
    if dead:
        says += f" The first {dead} fail" if dead > 1 else " The first fails"
        says += " for certain."
    rules = Side(says=says, places=mine[:MOST])
    name = t.name.rpartition("::")[2]
    model = Side(
        says=f"{name}, {'a test that exists' if t.existing else 'to be written'}. "
        f"Input: {sentence(t.input)}"
    )
    if t.existing and name in listed:
        verdict, why = "agree", "Both name this test. It was not run."
    elif t.existing:
        verdict, why = "differ", "The rules do not have this test on their list."
    else:
        verdict = "model"
        why = "The rules choose among tests that exist. The model proposes a new one."
    return Question(
        asks="Which test would show it?",
        model=model,
        rules=rules,
        verdict=verdict,
        why=why,
    )


def compare(g, a, d, texts):
    """What both said about the same edits, or nothing if one of them said nothing."""
    if d.status not in ("findings", "none", "unclear"):
        return None
    unread = [e for e in a.syntax.errors if e.certain]
    if a.measured == "none":
        if not unread:
            return None
        questions = [running(a, d, unread)]
        if d.findings:
            questions.append(noticed(d))
        same = questions[0].verdict == "agree"
        return Versus(
            questions=questions,
            breaks=0,
            both=1,
            agree=int(same),
            part=0,
            track=track(),
            prefer=preferred(a, d),
        )
    questions = [running(a, d, unread)] if unread else []
    questions.append(whether(a, d))
    if d.findings:
        questions.append(outcome(a, d))
    if a.breaks:
        questions.append(fitting(g, a, d))
    if d.findings:
        questions += [where(g, a, d), testing(a, d)]
    both = [q for q in questions if q.verdict in ("agree", "differ", "part")]
    seen = known({**g.sources, **texts})
    fits = next((q.verdict for q in questions if q.asks == FITS), "")
    prefer = preferred(a, d, fits)
    if seen:
        judge(g, a, d, seen, questions)
        prefer = settled(questions, prefer)
    return Versus(
        questions=questions,
        breaks=len(a.breaks),
        both=len(both),
        agree=sum(q.verdict == "agree" for q in both),
        part=sum(q.verdict == "part" for q in both),
        known=seen,
        track=track(),
        prefer=prefer,
        risk=after_answer(a, d),
    )


def settled(questions, prefer):
    """For an edit that was run it is known who is right, so that counts for more."""
    model = [q.model.right for q in questions if q.model.right is not None]
    rules = [q.rules.right for q in questions if q.rules.right is not None]
    if not model or not rules or all(model) == all(rules):
        return prefer
    side, names = ("model", MODEL) if all(model) else ("rules", RULES)
    who, other = ("AI", "static analysis")[:: 1 if side == "model" else -1]
    return prefer.model_copy(
        update={
            "side": side,
            "says": names,
            "why": "This very edit was run to test CodeAtlas, so the right answers are "
            f"known. The {who} was right in all it said, and the {other} was not.",
        }
    )


def judge(g, a, d, seen, questions):
    """Tells each side whether it was right, for an edit that was run."""
    model = grade_model(g, d, seen, edited(g, a))
    rules = grade_rules(g, a, seen)
    by = {q.asks: q for q in questions}
    q = by["Does anything behave differently?"]
    q.model.right, q.rules.right = model.verdict, rules.verdict
    q.ran = (
        f"Yes, for {seen.differing} of the {seen.tried} inputs that were tried."
        if seen.changes
        else f"No. All {seen.tried} inputs that were tried gave the same."
    )
    if q := by.get("For which input, and what happens to it?"):
        q.model.right = bool(model.outcome)
        if seen.examples:
            e = seen.examples[0]
            q.ran = f"{e.entry}, {e.input}. Before: {e.before} After: {e.after}"
        else:
            q.ran = "No input that was tried shows a difference."
    if q := by.get("Where would somebody notice?"):
        for side, grade in ((q.model, model), (q.rules, rules)):
            side.right = not grade.missed and not grade.wrong
        q.ran = f"{some(seen.entries)}." if seen.entries else "Nowhere."
