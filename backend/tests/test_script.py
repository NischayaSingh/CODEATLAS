"""TypeScript, JavaScript and Solidity: imports, routes, rules, flows and diffs."""

import pytest

from codeatlas.analysis.intel import read_diff
from codeatlas.analysis.report import build
from codeatlas.analysis.rules import rules_in
from codeatlas.indexing.engine import index
from codeatlas.indexing.modules import Modules
from codeatlas.views.architecture import architecture
from codeatlas.views.business import business
from codeatlas.views.flow import cfg


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))

    def make(files):
        root = tmp_path / "app"
        for path, source in files.items():
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(source)
        return index(root, persist=False)

    return make


def named(g, name):
    return next(n for n in g.nodes.values() if n.name == name and n.path)


def links(g, name, *kinds):
    """What a function leads to, as names, leaving out what is not known."""
    return {
        g.nodes[e.dst].name
        for e in g.edges
        if g.nodes[e.src].name == name
        and e.kind in (kinds or ("CALLS", "INSTANTIATES", "ROUTES_TO"))
        and e.resolution != "unresolved"
    }


def test_imports_are_found_the_way_the_project_writes_them():
    sources = dict.fromkeys(
        [
            "web/src/lib/api.ts",
            "web/src/ui/index.tsx",
            "web/src/app.tsx",
            "packages/kit/src/index.ts",
            "contracts/src/Vault.sol",
            "old/util.js",
        ],
        "",
    )
    modules = Modules(
        sources,
        {
            "web/tsconfig.json": """{
              // paths may have comments
              "compilerOptions": {"paths": {"@/*": ["./src/*"]},},
            }""",
            "packages/kit/package.json": '{"name": "@shop/kit", "main": "dist/index.js"}',
            "contracts/remappings.txt": "@vault/=src/",
        },
    )
    app = "web/src/app.tsx"
    assert modules.find(app, "@/lib/api") == "web/src/lib/api.ts"
    assert modules.find(app, "./lib/api.js") == "web/src/lib/api.ts"
    assert modules.find(app, "./ui") == "web/src/ui/index.tsx"
    assert modules.find(app, "@shop/kit") == "packages/kit/src/index.ts"
    assert modules.find("contracts/test/a.sol", "@vault/Vault.sol") == (
        "contracts/src/Vault.sol"
    )
    assert modules.find(app, "react") == ""
    # Without settings, a shortcut that fits one file is still followed.
    assert Modules(sources, {}).find(app, "@/lib/api") == "web/src/lib/api.ts"


def test_a_page_reaches_the_database_through_the_api(project):
    g = project(
        {
            "api/main.py": "from fastapi import FastAPI\n"
            "app = FastAPI()\n\n\n"
            '@app.post("/orders/{key}")\n'
            "def save_order(key, db):\n"
            '    db.execute("INSERT INTO orders VALUES (1)")\n',
            "web/app/shop/[id]/page.tsx": "export default function Shop({ id }) {\n"
            "  const buy = async () => {\n"
            "    await fetch(`${API}/orders/${id}`, { method: 'POST' });\n"
            "  };\n"
            "  return <button onClick={buy}>Buy</button>;\n}\n",
            "web/app/layout.tsx": "export default function Layout({ children }) {\n"
            "  return <html>{children}</html>;\n}\n",
        }
    )
    assert links(g, "PAGE /shop/{id}") == {"Shop"}
    assert links(g, "buy", "HTTP_CALLS") == {"POST /orders/{key}"}
    assert not [n.name for n in g.nodes.values() if n.is_dead]
    report = build(g, [named(g, "save_order").id])
    assert "PAGE /shop/{id}" in {t.steps[0].name for t in report.trails}


def test_values_are_not_mistaken_for_functions(project):
    g = project(
        {
            "a.ts": "export function save() {}\nexport function open() {}\n",
            "b.ts": 'import { save, open } from "./a";\n'
            "export function run(save, rows) {\n"
            "  save();\n  rows.map((open) => open.id);\n  rows.filter(Boolean);\n}\n"
            "export function start() {\n  save();\n}\n",
        }
    )
    assert links(g, "run") == set()
    assert links(g, "start") == {"save"}


def test_rules_read_like_the_code(project):
    g = project(
        {
            "rules.ts": "export async function pay(order, res) {\n"
            "  if (!order) {\n    return res.status(404).json({ error: 'No such order' });\n  }\n"
            "  if (order.total > 500) throw new LimitError(`At most ${MAX} at once`);\n"
            "  const fee = order.total * 0.02;\n"
            "  try {\n    await charge(fee);\n  } catch (e) {\n    return next(new Error('Payment failed'));\n  }\n"
            "}\n",
            "Vault.sol": "contract Vault is Ownable {\n"
            "  uint256 public total;\n"
            "  error Closed();\n"
            "  function take(uint256 n) external onlyOwner {\n"
            '    require(n <= total && n > 0, "Bad amount");\n'
            "    if (total == 1) revert Closed();\n"
            "    total -= n;\n  }\n}\n",
        }
    )
    found = {(r.kind, r.text, r.when) for r in rules_in(g, named(g, "pay"), own=True)}
    assert found == {
        ("refusal", "No such order", "!order"),
        ("refusal", "At most MAX at once", "order.total > 500"),
        ("calculation", "const fee = order.total * 0.02", ""),
        ("refusal", "Payment failed", "“Error” is raised"),
    }
    found = {(r.text, r.when) for r in rules_in(g, named(g, "take"))}
    assert found == {
        ("Only the owner may do this", "msg.sender != owner()"),
        ("Bad amount", "!(n <= total && n > 0)"),
        ("Closed", "total == 1"),
    }
    steps = [s.label for s in business(g, named(g, "take").id).stops]
    assert steps[:3] == [
        "Take",
        "msg.sender != owner()?",
        "Reject: Only the owner may do this",
    ]
    assert len(cfg(g, named(g, "pay").id).stops) > 5


def test_contract_libraries_are_outside_systems(project):
    g = project(
        {
            "src/A.sol": 'import "@openzeppelin/contracts/token/ERC20/ERC20.sol";\n'
            "contract A is ERC20 { function f() external { _mint(msg.sender, 1); } }\n",
            "web/a.ts": 'import fs from "node:fs";\nimport { ethers } from "ethers";\n'
            "export const go = () => new ethers.Contract(fs.readFileSync('x'));\n",
        }
    )
    model = architecture(g)
    names = {c.label for c in model.components}
    assert {"@openzeppelin/contracts", "ethers"} <= names and "fs" not in names


FILES = {
    "src/total.ts": "export function total(rows) {\n  return rows.length;\n}\n",
    "src/cart.ts": 'import { total } from "./total";\n\n'
    "export function cart(rows) {\n  return total(rows);\n}\n",
}


def test_a_moved_file_is_still_asked_for(project):
    g = project(FILES)
    moved = (
        "diff --git a/src/total.ts b/lib/total.ts\nsimilarity index 100%\n"
        "rename from src/total.ts\nrename to lib/total.ts\n"
    )
    reading = read_diff(g, moved)
    assert reading.broken == ["It moves src/total.ts, which src/cart.ts still uses"]
    # A folder with an index file answers to the same address.
    fine = moved.replace("lib/total.ts", "src/total/index.ts")
    assert read_diff(g, fine).broken == []


def test_a_removed_export_is_still_imported(project):
    after = {**FILES, "src/total.ts": "export const other = 1;\n"}
    diff = (
        "diff --git a/src/total.ts b/src/total.ts\n--- a/src/total.ts\n"
        "+++ b/src/total.ts\n@@ -1,3 +1 @@\n-export function total(rows) {\n"
        "-  return rows.length;\n-}\n+export const other = 1;\n"
    )
    reading = read_diff(project(after), diff)
    assert reading.broken == [
        "It takes total out of src/total.ts, which src/cart.ts still imports"
    ]


def test_a_change_to_a_state_variable_reaches_its_users(project):
    g = project(
        {
            "V.sol": "contract V {\n  uint256 cap = 5;\n\n"
            "  function f(uint256 a) external { require(a < cap); }\n"
            "  function other() external {}\n}\n"
        }
    )
    diff = "--- a/V.sol\n+++ b/V.sol\n@@ -2 +2 @@\n-  uint256 cap = 4;\n+  uint256 cap = 5;\n"
    assert {g.nodes[i].name for i in read_diff(g, diff).ids} == {"f"}


def test_broken_and_generated_files_do_not_stop_the_rest(project):
    g = project(
        {
            "a.ts": "export function fine() {}\n",
            "b.ts": "export function broken( { return ;;; }}}\n",
            "vendor/jquery-3.min.js": "function hidden(){}",
            "types.d.ts": "declare function declared(): void;\n",
        }
    )
    names = {n.name for n in g.nodes.values()}
    assert "fine" in names
    assert not names & {"hidden", "declared"}
