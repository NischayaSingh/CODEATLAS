"""What a project says about itself, in its README or its package file."""

import json
import re
import tomllib
from pathlib import Path

NAMES = re.compile(r"^readme(\.(md|markdown|mdown|rst|txt|adoc))?$", re.I)
PACKAGES = ("package.json", "pyproject.toml")
# The opening is all that is shown, so the rest of a long one is not kept.
LONGEST = 20_000


def introduction(root, paths):
    """The path and text of the README at the top of a project, or else of the file that
    describes its package. The text is only shown, and never followed."""
    top = {p for p in paths if "/" not in p}
    named = sorted((p for p in top if NAMES.match(p)), key=lambda p: (len(p), p))
    # A README in Markdown is meant to be read first when there are several.
    named.sort(key=lambda p: not p.lower().endswith((".md", ".rst")))
    for path in [*named, *(p for p in PACKAGES if p in top)]:
        file = Path(root) / path
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 1_000_000:
            continue
        text = file.read_text(encoding="utf-8-sig", errors="replace")
        text = text[:LONGEST] if path in named else package(path, text)
        if opening(text):
            return path, text
    return "", ""


def package(path, text):
    """The description in a package file."""
    try:
        if path.endswith(".json"):
            said = json.loads(text).get("description")
        else:
            data = tomllib.loads(text)
            tool = data.get("tool", {}).get("poetry", {})
            said = data.get("project", {}).get("description") or tool.get("description")
    except (ValueError, AttributeError):
        return ""
    return said if isinstance(said, str) else ""


def plain(text):
    """Text without the marks of Markdown, HTML and reStructuredText."""
    text = re.sub(r"!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])", " ", text)
    text = re.sub(r"\[([^\]]*)\](\([^)]*\)|\[[^\]]*\])", r"\1", text)
    text = re.sub(r"`([^`<]+?)\s*<[^>`]*>`__?", r"\1", text)
    text = re.sub(r"\[([^\[\]]+)\]", r"\1", text)
    text = re.sub(r"</?[a-zA-Z][^>]*>|<https?://[^>]*>", " ", text)
    text = re.sub(r"[*`]+|(?<!\w)_+|_+(?!\w)|\\(?=[^\w\s])", "", text)
    text = re.sub(r"&(nbsp|amp|lt|gt|mdash|ndash);", " ", text)
    return " ".join(text.split())


NOT_PROSE = re.compile(
    r"^(\s{4,}|\s*([-*+]\s|\d+[.)]\s|\||>|#|\.\. |:\w+:|={3,}|-{3,}|~{3,}|\[!|<!--|<\w+[^>]*>\s*$))"
)
# These greet or warn, and do not say what the project is.
ASIDE = re.compile(
    r"^(note|warning|important|table of contents|contents|thanks|welcome|see also|"
    r"documentation|license|copyright|status|build)\b|^\W*$",
    re.I,
)


def paragraphs(text):
    """The paragraphs of running text, in order, with the heading each stands under."""
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"(?ms)^(```|~~~).*?^\1", "\n", text)
    heading, block = "", []
    rows = [*text.splitlines(), ""]
    for i, row in enumerate(rows):
        under = rows[i + 1].strip() if i + 1 < len(rows) else ""
        title = re.match(r"\s{0,3}#{1,6}\s+(.*)", row)
        if title or (row.strip() and re.fullmatch(r"([=\-~^*])\1{2,}", under)):
            if block:
                yield heading, plain(" ".join(block))
                block = []
            heading = plain(title[1] if title else row)
        elif not row.strip() or NOT_PROSE.match(row):
            if block:
                yield heading, plain(" ".join(block))
                block = []
        else:
            block.append(row.strip())


def sentences(text, most=320):
    """As many whole sentences as fit."""
    kept = ""
    for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])", text):
        if kept and len(kept) + len(part) > most:
            break
        kept = f"{kept} {part}".strip()
    return kept if len(kept) <= most + 160 else kept[:most].rsplit(" ", 1)[0] + "…"


def opening(text):
    """The first words of a README that say what the project is."""
    if not text:
        return ""
    found = [p for _, p in paragraphs(text)][:12]
    for words in found:
        if len(re.findall(r"[A-Za-z]{2,}", words)) >= 5 and not ASIDE.match(words):
            return re.sub(r"\s+Thanks\b[^.!]*[.!]$", "", sentences(words))
    return ""
