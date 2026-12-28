"""How sure the links behind a report are, which is another question than how much a
change puts at risk. A long list of guesses and a short list of certain calls can both
score 40, and should not be read the same way."""

from itertools import pairwise

from pydantic import BaseModel

from ..accuracy import measured

SPOKEN = {
    "py": "Python",
    "ts": "TypeScript and JavaScript",
    "sol": "Solidity",
    "java": "Java, tricky cases",
}


class Basis(BaseModel):
    level: str  # Strong, Fair or Thin
    links: int  # between the change and all that it reaches
    observed: int  # seen while the code ran
    read: int  # stated in the source
    inferred: int  # worked out from names and types
    unresolved: int  # calls near the change that lead somewhere unknown
    text: str
    # What tests against other projects say about the language of the change.
    limits: str = ""


def basis(g, net, result, open_calls):
    """`open_calls` is how many calls on the way could not be followed at all."""
    from ..live.traffic import recording

    ran = {(e.src, e.dst) for e in recording(g) or []}
    links = {}
    for a in result.affected:
        for one, two in pairwise(a.path):
            found = net.get_edge_data(one, two)
            if found:
                links[one, two] = found["edge"]
    observed = sum(k in ran or e.resolution == "runtime" for k, e in links.items())
    guessed = sum(
        e.confidence < 1 and k not in ran and e.resolution != "runtime"
        for k, e in links.items()
    )
    read = len(links) - observed - guessed
    sure = (read + observed) / len(links) if links else 1
    level = "Strong" if sure >= 0.9 else "Fair" if sure >= 0.6 else "Thin"
    if open_calls:
        # What is not known could be anything, so it is never the best grade.
        level = "Thin" if level == "Thin" or open_calls > len(links) else "Fair"
    parts = []
    if links:
        many = f"{len(links):,} links" if len(links) > 1 else "one link"
        parts.append(f"The report follows {many}")
        kinds = [
            f"{n:,} {said}"
            for n, said in (
                (observed, "seen while the code ran"),
                (read, "stated in the code"),
                (guessed, "worked out from names and types"),
            )
            if n
        ]
        parts[-1] += f": {', '.join(kinds)}."
    else:
        parts.append("No link to other code was found.")
    if open_calls:
        calls = "calls lead" if open_calls > 1 else "call leads"
        parts.append(f"{open_calls:,} {calls} somewhere the source does not say.")
    return Basis(
        level=level,
        links=len(links),
        observed=observed,
        read=read,
        inferred=guessed,
        unresolved=open_calls,
        text=" ".join(parts),
        limits=limits(g, result.changed),
    )


def limits(g, changed):
    """How many calls are found at all in the language of the change, as measured."""
    langs = {g.nodes[i].lang for i in changed if i in g.nodes}
    rows = {m.language: m for m in measured()}
    said = []
    for lang in sorted(langs & SPOKEN.keys()):
        if row := rows.get(SPOKEN[lang]):
            name = row.language.partition(",")[0]
            where = "tricky test programs" if "," in row.language else "real projects"
            said.append(f"{row.recall:.0%} of the calls in {name}")
            said[-1] += f" ({where})"
    if not said:
        return ""
    return (
        f"In tests against other projects, CodeAtlas finds {' and '.join(said)}. A link "
        "that it misses is not in this report."
    )
