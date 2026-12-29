"""What the parsers say about edits, before anybody else says anything about them.

A draft that cannot be parsed has no functions, callers or behaviour. So neither the
rules nor a model may say what it does: whatever they said would be about the version
before it, or made up. This is asked for the very text that a request carries, and the
answer names the revision of it, so that nobody takes it for another draft.
"""

import sys

from pydantic import BaseModel, Field

from ..adapters.registry import suffix
from ..adapters.syntax import errors
from ..indexing.engine import safe_parse
from ..indexing.modules import SOLIDITY
from . import meaning
from .intel import some


class Diagnostic(BaseModel):
    """One syntax error, as the parser reports it."""

    path: str
    line: int
    column: int = 0  # from 1, or 0 where the parser does not say
    text: str
    parser: str
    source: str = ""  # the line, as it is in the draft
    # False if CodeAtlas could not follow a file that may well be correct.
    certain: bool = True
    # Whether the original cannot be parsed either.
    earlier: bool = False

    @property
    def said(self):
        """What the parser says, with the line unless it names that itself."""
        named = f"line {self.line}" in self.text
        return self.text if named else f"{self.text}, line {self.line}"


class Unchecked(BaseModel):
    """An edited file in which a syntax error could go unnoticed."""

    path: str
    why: str


class Syntax(BaseModel):
    revision: int = 0
    errors: list[Diagnostic] = Field(default_factory=list)
    unchecked: list[Unchecked] = Field(default_factory=list)
    # What there is to do about the errors, for every screen that has to say it.
    headline: str = ""


def parser(path):
    if path.endswith(".py"):
        return f"Python {sys.version_info.major}.{sys.version_info.minor}"
    if path.endswith(".java"):
        return "Bracket check for Java"
    return "Solidity parser" if path.endswith(SOLIDITY) else "TypeScript parser"


def headline(found):
    """What to do, in one line."""
    sure = [d for d in found if d.certain]
    if not sure:
        names = some([d.path.rpartition("/")[2] for d in found], 2)
        return f"Analysis incomplete — CodeAtlas cannot follow {names}" if found else ""
    at = some([f"{d.path.rpartition('/')[2]} at line {d.line}" for d in sure], 2)
    many = "errors" if len(sure) > 1 else "error"
    return f"Analysis incomplete — fix the syntax {many} in {at}"


def blind(path, before):
    """Why a syntax error in this file could go unnoticed, if it could."""
    if not meaning.checked(path):
        return f"CodeAtlas has no syntax check for {suffix(path)} files"
    if path.endswith(".java"):
        return "Only the brackets of Java are checked"
    if not path.endswith(".py") and errors(meaning.parsed(path, before)):
        return "The parser could not read all of the original either"
    return ""


def check(g, texts):
    """The syntax errors in some edited files, given as their texts by path."""
    found, unchecked = [], []
    trouble = {e.partition(": ")[0] for e in g.errors}
    for path, text in texts.items():
        before = g.sources[path]
        wrong = meaning.mistake(path, text, before)
        # What stopped CodeAtlas before the edit as well is not news about the edit.
        if not wrong and path not in trouble and safe_parse((path, text))[1]:
            said = "CodeAtlas cannot follow it, though it may be correct"
            wrong = meaning.Mistake(1, said, certain=False)
        if wrong:
            rows = text.splitlines()
            found.append(
                Diagnostic(
                    path=path,
                    **wrong._asdict(),
                    parser=parser(path) if wrong.certain else "CodeAtlas",
                    source=rows[wrong.line - 1][:300]
                    if wrong.line <= len(rows)
                    else "",
                    earlier=wrong.certain and bool(meaning.mistake(path, before)),
                )
            )
        elif why := blind(path, before):
            unchecked.append(Unchecked(path=path, why=why))
    return Syntax(errors=found, unchecked=unchecked, headline=headline(found))


def stopped(syntax):
    """The files whose drafts have an error that a parser confirms."""
    return {d.path for d in syntax.errors if d.certain}
