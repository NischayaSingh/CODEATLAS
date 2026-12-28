import hashlib
import logging
import os
import re

from pydantic import BaseModel, Field

from ..analysis.detect import trouble
from ..indexing.engine import db
from . import github_copilot, recipes

log = logging.getLogger(__name__)


class ViewContext(BaseModel):
    mode: str
    level: int = Field(ge=0, le=3)
    domains: list[str]


class Question(BaseModel):
    repo: str
    question: str = Field(min_length=1, max_length=4000)
    selection: str = ""
    view: ViewContext | None = None


class Answer(BaseModel):
    answer_md: str
    evidence_node_ids: list[str]
    evidence_edge_ids: list[str]
    highlighted_path: list[str] = Field(default_factory=list)
    # grounded, partial, ungrounded, or names: found by searching, not explained.
    grounding: str
    tool_trace: list[str]
    cached: bool = False
    mode: str = "offline"
    # Why the language model that is set up did not write this.
    note: str = ""


# A name may itself end in a bracket, as in list[str].
CITATION = r"\[\[node:(.*?)\]\](?!\])"


def validate(g, text, allowed):
    cited = []
    rejected = []

    def replace(m):
        key = m[1]
        if key in g.nodes and key in allowed:
            cited.append(key)
            return m[0]
        rejected.append(key)
        return "[unverified reference]"

    safe = re.sub(CITATION, replace, text)
    claims = {
        "calls": "CALLS",
        "imports": "IMPORTS",
        "writes": "WRITES",
        "reads": "READS",
        "performs": "PERFORMS",
        "copies": "COPIES",
        "instantiates": "INSTANTIATES",
        "routes to": "ROUTES_TO",
    }
    verified = {(e.src, e.kind, e.dst) for e in g.edges}

    def relation(m):
        if (m[1], claims[m[2].lower()], m[3]) in verified:
            return m[0]
        rejected.append(m[0])
        return "[unsupported relationship]"

    safe = re.sub(
        r"\[\[node:(.+?)\]\]\s+(calls|imports|writes|reads|performs|copies|instantiates|routes to)\s+\[\[node:(.+?)\]\](?!\])",
        relation,
        safe,
        flags=re.I,
    )
    cited = re.findall(CITATION, safe)
    return (
        safe,
        list(dict.fromkeys(cited)),
        ("partial" if rejected else "grounded") if cited else "ungrounded",
    )


def place(key):
    """The file and the name in an ID, however its path and its kind are written."""
    where, _, name = key.partition("#")
    return re.sub(r"\W+", ".", where.split(":", 2)[-1]), name


def mend(text, allowed):
    """Put right how a citation is written, if the file and the name are right.

    Models write [[ID]] for [[node:ID]], or put another kind in front of the name.
    Only what the model was shown counts, so nothing it made up becomes a citation.
    """
    shown = {}
    for key in allowed:
        shown.setdefault(place(key), []).append(key)

    def right(m):
        key = m[1].removeprefix("node:")
        same = [key] if key in allowed else shown.get(place(key), [])
        return f"[[node:{same[0] if len(same) == 1 else key}]]"

    return re.sub(r"\[\[((?:node:)?\w+:\w+:.*?)\]\](?!\])", right, text)


def review(g, text, allowed):
    """What a model has to put right before its answer can be shown, if anything."""
    badge = validate(g, text, allowed)[2]
    if badge == "grounded":
        return ""
    unknown = [
        key
        for key in dict.fromkeys(re.findall(CITATION, text))
        if key not in g.nodes or key not in allowed
    ]
    if unknown:
        wrong = (
            "These IDs came from no tool and no fact: "
            + ", ".join(unknown[:5])
            + ". Look the symbols up and copy their IDs exactly, or leave them out."
        )
    elif badge == "ungrounded":
        wrong = (
            "Your answer cites no code. Cite the symbols that it is about as "
            "[[node:ID]], with IDs that a tool or a fact gave you."
        )
    else:
        wrong = "You state a relationship that the map does not have. Leave it out."
    return wrong + " Write the whole answer again, and do not mention this correction."


def answer_key(g, q):
    return hashlib.sha256(
        (
            "recipes-17"
            + g.model_dump_json(exclude={"timings"})
            + q.model_dump_json(exclude_none=True)
            + (github_copilot.model() or "offline")
            + os.getenv("CODEATLAS_API_BASE", "")
            + os.getenv("CODEATLAS_TOOL_CALLING", "1")
            + os.getenv("CODEATLAS_TOOL_LIMIT", "")
        ).encode()
    ).hexdigest()


def ask(g, q, *, cache_only=False):
    if q.view and not cache_only:
        view = q.view
        domains = [
            g.nodes[i]
            for i in dict.fromkeys(view.domains)
            if i in g.nodes and g.nodes[i].kind == "domain"
        ]
        node = g.nodes.get(q.selection)
        scale = ["Areas", "Folders", "Files", "Code"][view.level]
        detail = [
            "the main parts of your code",
            "how those parts fit together",
            "the files in each part",
            "individual pieces of code",
        ][view.level]
        busiest = max(domains, key=lambda d: d.metrics.fan_in, default=None)
        if node:
            standout = (
                f"[[node:{node.id}]] is used by {node.metrics.fan_in} "
                f"and uses {node.metrics.fan_out} other pieces of code."
            )
            if busiest and len(domains) == 1:
                standout = f"In {busiest.name}, " + standout
            suggestion = (
                f"While {node.name} is selected, open Impact to see what could break."
            )
        elif busiest:
            standout = (
                f"Of {len(domains)} visible parts, [[node:{busiest.id}]] "
                f"is used by {busiest.metrics.fan_in} other pieces of code."
            )
            suggestion = f"Select [[node:{busiest.id}]] to see its files."
        else:
            standout = "No named parts of the code are visible here."
            suggestion = "Recenter the map to see the whole project."
        lines = [
            f"What you're looking at: {view.mode} shows {detail} at the {scale} level.",
            f"What stands out: {standout}",
            f"Try next: {suggestion}",
        ]
        return Answer(
            answer_md="\n".join(lines),
            evidence_node_ids=[d.id for d in domains] + ([node.id] if node else []),
            evidence_edge_ids=[],
            grounding="grounded",
            tool_trace=["explain_view"],
        )
    cache_key = answer_key(g, q)
    with db() as conn:
        conn.execute(
            "create table if not exists ai_cache(key text primary key,answer text)"
        )
        row = conn.execute(
            "select answer from ai_cache where key=?", (cache_key,)
        ).fetchone()
        if row:
            return Answer.model_validate_json(row[0]).model_copy(
                update={"cached": True}
            )
    if cache_only:
        return None
    steps, ids, route, trace = recipes.answer(g, q.question, q.selection)
    text = "\n".join(steps) or "Nothing in the indexed code answers this question."
    mode, note = "offline", ""
    model = github_copilot.model()
    if model:
        try:
            from .agent import run

            allowed = set(ids)
            proposal = run(
                g,
                q.question,
                steps,
                allowed,
                trace,
                lambda text: review(g, mend(text, allowed), allowed),
            )
            ids = list(allowed)
            checked, refs, badge = validate(g, mend(proposal, allowed), set(ids))
            if badge == "grounded" and refs:
                text = checked
                mode = "model"
            else:
                note = "The AI answer did not hold against the code, so rules answered."
        except Exception as exc:  # noqa: BLE001 - provider failures use the local answer
            # Its kind only: what a provider says may quote the code that it was sent.
            log.warning("The model did not answer: %s", type(exc).__name__)
            trace.append("provider_unavailable")
            note = github_copilot.silence()
            if getattr(exc, "status_code", 0) == 429 and not github_copilot.chosen():
                note = trouble(exc) + " Until then, rules answer."
    text, refs, badge = validate(g, text, set(ids))
    if mode == "offline" and refs and "match_names" in trace:
        # Every reference exists, but nothing read them to see if they answer it.
        badge = "names"
    refset = set(refs)
    answer = Answer(
        answer_md=text,
        evidence_node_ids=refs,
        evidence_edge_ids=[
            e.id
            for e in g.edges
            if e.kind != "CONTAINS" and e.src in refset and e.dst in refset
        ],
        highlighted_path=route,
        grounding=badge,
        tool_trace=trace,
        mode=mode,
        note=note,
    )
    if model and mode == "offline":
        return answer
    with db() as conn:
        conn.execute(
            "insert or replace into ai_cache values(?,?)",
            (cache_key, answer.model_dump_json()),
        )
    return answer
