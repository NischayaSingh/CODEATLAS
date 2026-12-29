"""A test that a language model writes for an edit, with a stand-in for the model.

This shows what is sent, that only a test that fits the project is shown, and that no
command or package comes from the model. Nothing that a model writes is run here.
"""

import json

import pytest
from test_detect import (
    PAYMENTS,
    answering,
    asked_of,
    edit,
    request,
)
from test_detect import client as client
from test_detect import data as data
from test_detect import shop as shop

from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.analysis.newtest import (
    INSTRUCTIONS,
    Predicted,
    commands,
    only_types,
    setup,
    write_test,
)
from codeatlas.indexing.engine import index

GOOD = """import pytest

from shop.payments import ONLINE_LIMIT, check_payment


def test_the_limit_itself_can_be_paid():
    assert check_payment(ONLINE_LIMIT) is None
"""
WANTED = Predicted(
    name="test_the_limit",
    input="an order of exactly 5000",
    before="It is taken",
    after="ValueError",
    path=PAYMENTS,
)


def answer(code, assumes=()):
    return json.dumps(
        {"code": code, "shows": "The limit can be paid", "assumes": list(assumes)}
    )


def written(g, monkeypatch, *codes, texts=None, predicted=WANTED):
    sent = answering(monkeypatch, *map(answer, codes))
    return write_test(g, texts or edit(g), predicted), sent


def test_a_test_that_fits_is_shown_with_its_place_and_command(shop, monkeypatch):
    said, sent = written(shop, monkeypatch, GOOD)
    assert (said.status, said.requests, said.rejected) == ("answered", 1, [])
    assert said.code == GOOD and said.reaches
    assert said.path == "tests/test_payments_edit.py"
    assert said.path not in shop.sources
    assert said.run == "python -m pytest tests/test_payments_edit.py"
    # The model is told what to try and where the file goes. It gets no finding.
    question = asked_of(sent)
    assert question["predicted"]["input"] == WANTED.input
    assert question["predicted"]["original_does"] == WANTED.before
    assert question["write_it_to"] == said.path
    assert question["import_as"] == {PAYMENTS: "shop.payments"}
    assert "problems" not in question and "test_commands" not in question
    assert sent[0]["messages"][0]["content"] == INSTRUCTIONS


@pytest.mark.parametrize(
    "code, why",
    [
        (GOOD.replace("check_payment(ON", "check_payment(((ON"), "cannot be parsed"),
        (GOOD.replace("assert ", ""), "it checks nothing"),
        (GOOD.replace("def test_", "def look_"), "no test was found"),
        (
            GOOD.replace("ONLINE_LIMIT, check", "MOST_ONLINE, check"),
            "shop.payments has no MOST_ONLINE",
        ),
        (GOOD.replace("shop.payments", "shop.paying"), "no module shop.paying"),
        (GOOD.replace("import pytest", "import shop_testkit"), "package shop_testkit"),
        ("def test_sum():\n    assert 1 + 1 == 2\n", "does not load the edited code"),
        (
            GOOD
            + "\n\ndef test_b(monkeypatch):\n"
            + '    monkeypatch.setattr("shop.payments.bank", None)\n',
            "shop.payments has no bank",
        ),
    ],
)
def test_what_does_not_fit_goes_back_once_and_is_never_shown(
    shop, monkeypatch, code, why
):
    said, sent = written(shop, monkeypatch, code)
    assert (said.status, said.code, said.run, said.requests) == ("rejected", "", "", 2)
    assert why in said.rejected[0]
    assert why in asked_of(sent, 1)["your_test_that_failed"]["why"]
    said, _ = written(shop, monkeypatch, code, GOOD)
    assert (said.status, said.code, said.requests) == ("answered", GOOD, 2)


def test_an_answer_that_cannot_be_read_is_asked_for_once_more(shop, monkeypatch):
    replies = ["Here is a test for you.", answer(GOOD)]
    answering(monkeypatch, *replies)
    said = write_test(shop, edit(shop), WANTED)
    assert (said.status, said.code, said.requests) == ("answered", GOOD, 2)
    answering(monkeypatch, replies[0])
    said = write_test(shop, edit(shop), WANTED)
    assert (said.status, said.requests) == ("unavailable", 2) and "form" in said.note
    # Copilot has filled in the schema itself, with the answer where the types were.
    filled = {"additionalProperties": False, "title": "Answer"}
    filled["properties"] = json.loads(answer(GOOD)) | {"required": ["code"]}
    answering(monkeypatch, json.dumps(filled))
    said = write_test(shop, edit(shop), WANTED)
    assert (said.status, said.code, said.requests) == ("answered", GOOD, 1)


def test_code_with_a_syntax_error_can_have_a_test_too(shop, monkeypatch):
    # It passes with the original, and cannot even start with the edit.
    texts = edit(shop, (PAYMENTS, "check_payment(total):", "check_payment(total"))
    said, sent = written(shop, monkeypatch, GOOD, texts=texts)
    assert said.status == "answered" and list(asked_of(sent)["import_as"]) == [PAYMENTS]


def test_the_project_says_how_many_tests_it_has(shop, tmp_path):
    def of(g, path):
        text = g.sources[path] + "\nMORE = 1\n"
        return analyse(g, [Draft(path=path, text=text)]).project_tests

    assert of(shop, PAYMENTS) > 1
    (tmp_path / "a.py").write_text("def one():\n    return 1\n")
    assert of(index(tmp_path, persist=False), "a.py") == 0


# TypeScript ----------------------------------------------------------------

DIALOG = "client/src/pages/Dialog.tsx"
FILES = {
    "client/package.json": json.dumps(
        {"name": "client", "private": True, "dependencies": {"react": "^19"}}
    ),
    "client/src/lib/money.ts": "export const cents = (n: number) => n * 100;\n",
    DIALOG: "import React from 'react';\n"
    "import { cents } from '@/lib/money';\n\n"
    "export default function Dialog({ fee }: { fee: number }) {\n"
    "  return <p>{fee > 10 ? cents(fee) : 0}</p>;\n}\n",
}
SHOWN = """// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import Dialog from './Dialog';

vi.mock('@/lib/money', () => ({ cents: () => 7 }));
afterEach(cleanup);

it('shows nothing for a fee of ten', () => {
  render(<Dialog fee={10} />);
  expect(screen.getByText('0')).toBeTruthy();
});
"""


@pytest.fixture
def web(tmp_path):
    for path, text in FILES.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    return index(tmp_path, persist=False)


def test_a_script_gets_a_test_beside_it_and_the_packages_that_are_missing(
    web, monkeypatch
):
    texts = edit(web, (DIALOG, "fee > 10", "fee >= 10"))
    said, sent = written(web, monkeypatch, SHOWN, texts=texts, predicted=Predicted())
    assert (said.status, said.rejected) == ("answered", [])
    assert said.path == "client/src/pages/Dialog.test.tsx" and said.reaches
    assert said.run == "cd client && npx vitest run src/pages/Dialog.test.tsx"
    # React is there already.
    assert said.install == (
        "cd client && npm install -D vitest @testing-library/react jsdom "
        "@testing-library/dom"
    )
    assert asked_of(sent)["packages"] == ["react"]
    assert asked_of(sent)["import_as"] == {DIALOG: "./Dialog"}


@pytest.mark.parametrize(
    "old, new, why",
    [
        ("import Dialog from", "import { Dialog } from", "does not export Dialog"),
        ("'./Dialog'", "'../Dialog'", "leads to no file"),
        ("vi.mock('@/lib/money'", "vi.mock('@/lib/cash'", "“@/lib/cash” leads to no"),
        ("'@testing-library/react'", "'react-testing-kit'", "package react-testing"),
    ],
)
def test_a_script_that_imports_what_is_not_there_is_not_shown(
    web, monkeypatch, old, new, why
):
    texts = edit(web, (DIALOG, "fee > 10", "fee >= 10"))
    said, _ = written(web, monkeypatch, SHOWN.replace(old, new), texts=texts)
    assert said.status == "rejected" and said.install == ""
    assert why in said.rejected[0]


def test_the_runner_is_the_one_that_the_project_has(web):
    web.settings["client/package.json"] = json.dumps({"devDependencies": {"jest": "1"}})
    assert setup(web, DIALOG).runner == "jest"
    web.settings["client/package.json"] = json.dumps(
        {"scripts": {"test": "node --test"}}
    )
    assert setup(web, DIALOG).runner == "node:test"


# The request ----------------------------------------------------------------


def test_nothing_is_sent_without_consent(client, monkeypatch):
    sent = answering(monkeypatch, answer(GOOD))
    body = request(client, consent=False) | {"predicted": WANTED.model_dump()}
    assert client.post("/drafts/test", json=body).status_code == 403
    assert not sent
    body = request(client, revision=3) | {"predicted": WANTED.model_dump()}
    said = client.post("/drafts/test", json=body).json()
    assert (said["status"], said["revision"]) == ("answered", 3)
    monkeypatch.delenv("CODEATLAS_MODEL")
    said = client.post("/drafts/test", json=body).json()
    assert said["status"] == "unavailable" and len(sent) == 1


def test_a_test_goes_to_the_nearest_tests_of_a_project_with_several(tmp_path):
    files = {
        "backend/app/core.py": "def one():\n    return 1\n",
        "backend/app/samples/tests/test_a.py": "def test_a():\n    assert True\n",
        "backend/tests/test_other.py": "def test_other():\n    assert True\n",
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    g = index(tmp_path, persist=False)
    assert setup(g, "backend/app/core.py").path == "backend/tests/test_core_edit.py"


def test_node_is_given_a_loader_for_typescript(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts": {"test": "node --test"}}')
    (tmp_path / "price.ts").write_text("export const price = () => 1;\n")
    (tmp_path / "plain.js").write_text("export const plain = () => 1;\n")
    g = index(tmp_path, persist=False)
    s = setup(g, "price.ts")
    assert s.runner == "node:test"
    install, run = commands(s, "", "price.test.ts")
    assert install == "npm install -D tsx"
    assert run == "npx tsx --test price.test.ts"
    assert commands(setup(g, "plain.js"), "", "plain.test.mjs") == (
        "",
        "node --test plain.test.mjs",
    )


# Types ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "before, after, alone",
    [
        ("type A = { a: string; b?: number };", "type A = { a: string };", True),
        ("f<{ a: string }>(x);", "f<{ b: string }>(x);", True),
        ("const f = (a: string) => a;", "const f = (a?: number) => a;", True),
        ("const a = b as string;", "const a = b!;", True),
        ("import type { A } from './a';", "import type { B } from './b';", True),
        ("export interface A { a: 1 }", "export interface A { a: 2 }", True),
        ("const f = (a: string) => a;", "const f = (b: string) => b;", False),
        ("import { A } from './a';", "import { B } from './b';", False),
        ("enum A { a = 1 }", "enum A { a = 2 }", False),
        (
            "class A { constructor(a: B) {} }",
            "class A { constructor(private a: B) {} }",
            False,
        ),
        # A comment is no type, and code that cannot be read is not judged.
        ("const a = 1;", "const a = 1; // one", False),
        ("type A = { a: string };", "type A = { a: string ;", False),
    ],
)
def test_types_are_told_from_what_runs(before, after, alone):
    assert only_types("a.ts", before, after) is alone
    assert not only_types("a.js", before, after)


def test_an_edit_to_types_is_checked_by_typescript_and_not_by_a_test(web, monkeypatch):
    about = Predicted(path=DIALOG)
    texts = edit(web, (DIALOG, "{ fee: number }", "{ cost: number }"))
    said, sent = written(web, monkeypatch, SHOWN, texts=texts, predicted=about)
    # No test could notice it, so no model is asked for one.
    assert (said.status, said.code, sent) == ("checker", "", [])
    assert said.install == "cd client && npm install -D typescript"
    known = "client/tsconfig.json" in web.settings
    assert said.run.startswith("cd client && npx tsc --noEmit") and known == (
        "Dialog.tsx" not in said.run
    )
    # A project that is parted needs another way to check all of it.
    web.settings["client/tsconfig.json"] = '{"references": [{"path": "./a.json"}]}'
    said, _ = written(web, monkeypatch, SHOWN, texts=texts, predicted=about)
    assert said.run == "cd client && npx tsc -b --noEmit"
