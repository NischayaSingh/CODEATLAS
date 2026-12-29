"""Bind the guides in docs/ into docs/CodeAtlas-Documentation.pdf.

uv run --no-project --with markdown python scripts/docs_pdf.py [path to Chrome]
"""

import datetime
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PARTS = {
    "Overview": ROOT / "README.md",
    "Who CodeAtlas is for": DOCS / "USE_CASES.md",
    "Requirements coverage": DOCS / "REQUIREMENTS.md",
    "User guide": DOCS / "USER_GUIDE.md",
    "AI Impact": DOCS / "AI_IMPACT.md",
    "A real change, step by step": DOCS / "WALKTHROUGH.md",
    "System architecture": DOCS / "ARCHITECTURE.md",
    "Setup and operation": DOCS / "SETUP.md",
    "Testing, accuracy and performance": DOCS / "TESTING.md",
    "What the risk score is based on": DOCS / "RISK.md",
    "API, command line and MCP reference": DOCS / "API.md",
}
# Of the README, only what is not said again in a later part.
OVERVIEW = ("Who it is for", "What it does", "Supported languages")
STYLE = """
@page { size: A4; margin: 17mm 16mm 18mm; @bottom-center {
  content: counter(page); font: 9pt "Iowan Old Style", Georgia, serif; color: #5d564a } }
@page :first { @bottom-center { content: "" } }
body { font: 10pt/1.5 "Avenir Next", "Helvetica Neue", Arial, sans-serif; color: #1f2733 }
h1, h2, h3, nav { font-family: "Iowan Old Style", Georgia, serif; color: #1f365c }
h1 { font-size: 23pt; border-bottom: 1.5pt solid #a8812f; padding-bottom: 4pt; margin: 0 0 10pt }
h2 { font-size: 16pt; margin: 18pt 0 6pt } h3 { font-size: 12.5pt; margin: 14pt 0 4pt }
h1, h2, h3 { break-after: avoid } section { break-before: page }
table { width: 100%; border-collapse: collapse; font-size: 9pt; line-height: 1.4; margin: 6pt 0 12pt }
th { text-align: left; color: #1f365c; border-bottom: 1pt solid #1f365c }
th, td { padding: 4pt 5pt; vertical-align: top } td { border-bottom: .6pt solid #ded5c4 }
tr, img, pre { break-inside: avoid } img { width: 100%; border: .6pt solid #ded5c4 }
code { font: 8.6pt Menlo, monospace; background: #f3efe6; padding: 0 2pt; overflow-wrap: anywhere }
td:first-child code { overflow-wrap: normal; white-space: nowrap }
pre { background: #f3efe6; padding: 7pt 9pt; white-space: pre-wrap } pre code { padding: 0 }
a { color: inherit; text-decoration: none }
.cover { padding-top: 78mm } .cover h1 { font-size: 42pt; border: 0; margin: 0 }
.cover hr { width: 20mm; margin: 6pt 0 16pt; border: 0; border-top: 2pt solid #a8812f }
.cover p { font-size: 13pt; color: #5d564a; margin: 4pt 0 } nav { font-size: 12.5pt; margin-top: 12mm; line-height: 2 }
"""


def body(title, path):
    text = path.read_text()
    if title == "Overview":
        first, *rest = re.split(r"^## ", text, flags=re.MULTILINE)
        rest = [r for r in rest if r.startswith(OVERVIEW)]
        text = first + "".join("## " + r for r in rest)
    text = re.sub(r"^# .*$", f"# {title}", text, count=1, flags=re.MULTILINE)
    html = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    return html.replace('src="media/', f'src="{(DOCS / "media").as_uri()}/')


def main():
    today = datetime.datetime.now().astimezone().date()
    names = "".join(f"<li>{name}</li>" for name in PARTS)
    pages = "".join(f"<section>{body(*part)}</section>" for part in PARTS.items())
    html = (
        "<!doctype html><meta charset=utf-8><title>CodeAtlas documentation</title>"
        f"<style>{STYLE}</style><div class=cover><h1>CodeAtlas</h1><hr>"
        "<p>Interactive code visualization platform</p>"
        "<p>Code Red 2026 · Track 5 PS-2 · Project documentation</p>"
        f"<p>{today.day} {today:%B %Y}</p><nav><ol>{names}</ol></nav></div>{pages}"
    )
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "docs.html"
        page.write_text(html)
        chrome = sys.argv[1] if len(sys.argv) > 1 else CHROME
        subprocess.run(
            [chrome, "--headless", "--no-pdf-header-footer", f"--user-data-dir={folder}/chrome",
             f"--print-to-pdf={DOCS / 'CodeAtlas-Documentation.pdf'}", page.as_uri()],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip


if __name__ == "__main__":
    main()
