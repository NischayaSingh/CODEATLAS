"""GitHub Copilot as the model, with a stand-in for its SDK that keeps its signatures."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import tree_sitter._binding

from codeatlas.analysis import wording
from codeatlas.analysis.detect import detect
from codeatlas.analysis.drafts import Draft, analyse
from codeatlas.assistant import github_copilot
from codeatlas.assistant.copilot import Question, ask
from codeatlas.indexing.engine import index

SHOP = Path(wording.__file__).parents[1] / "samples" / "shop"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEATLAS_DATA", str(tmp_path / "data"))
    return index(SHOP, persist=False)


@pytest.fixture
def copilot(monkeypatch):
    """Set `script` to what the agent does; it gets the prompt and its tools."""
    stand_in = SimpleNamespace(
        script=None,
        sessions=[],
        runtime=None,
        prompt="",
        prompts=[],
        account=None,
        works=True,
    )

    class Closing:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    class Session(Closing):
        def __init__(self, tools):
            self.tools = {t.name: t for t in tools}
            self.listeners = []

        def on(self, listener):
            self.listeners.append(listener)

        async def send_and_wait(self, prompt, *, timeout=60.0):
            for listener in self.listeners:
                kind = SimpleNamespace(name="ASSISTANT_USAGE")
                listener(SimpleNamespace(type=kind, data=SimpleNamespace(model="m-1")))
            if prompt == "Are you there?":
                said = "Yes" if stand_in.works else ""
                return SimpleNamespace(data=SimpleNamespace(content=said))
            stand_in.prompt = prompt
            stand_in.prompts.append(prompt)

            def use(name, **arguments):
                call = SimpleNamespace(tool_name=name, arguments=arguments)
                return json.loads(self.tools[name].handler(call).text_result_for_llm)

            # A correction is plain text, in the same conversation.
            given = json.loads(prompt) if prompt[0] in "[{" else prompt
            said = stand_in.script(given, use)
            return SimpleNamespace(data=SimpleNamespace(content=said))

    class Client(Closing):
        def __init__(self, *, mode, runtime, github=None):
            assert mode == "empty"
            stand_in.runtime, stand_in.account = runtime, github

        async def create_session(self, *, model, system_message, tools, mcp):
            stand_in.sessions.append((model, system_message, tools))
            return Session(tools["definitions"])

    def tool(name, description, handler=None, parameters=None, skip_permission=False):
        return SimpleNamespace(name=name, handler=handler, parameters=parameters)

    def result(text_result_for_llm=""):
        return SimpleNamespace(text_result_for_llm=text_result_for_llm)

    library, tools = ModuleType("copilot"), ModuleType("copilot.tools")
    library.CopilotClient = Client
    library.RuntimeConnection = SimpleNamespace(
        for_spawned_stdio=lambda *, base_directory, env=None: SimpleNamespace(
            home=base_directory, env=env
        )
    )
    library.__spec__ = ModuleSpec("copilot", None)
    tools.Tool, tools.ToolResult = tool, result
    monkeypatch.setitem(sys.modules, "copilot", library)
    monkeypatch.setitem(sys.modules, "copilot.tools", tools)
    monkeypatch.setenv("CODEATLAS_MODEL", "copilot")
    return stand_in


def asked(g, question="How is the total worked out?"):
    return ask(g, Question(repo=g.id, question=question))


def test_copilot_reads_the_code_and_cites_it(shop, copilot):
    def script(prompt, use):
        assert prompt["question"] == "How is the total worked out?"
        found = use("search_symbols", query="calculate_total")[0]["id"]
        assert "TAX_RATE" in str(use("get_source", id=found)["source"])
        return f"[[node:{found}]] adds up the lines, then the tax."

    copilot.script = script
    a = asked(shop)
    assert (a.mode, a.grounding) == ("model", "grounded")
    assert "adds up the lines" in a.answer_md
    assert a.tool_trace[-2:] == ["search_symbols", "get_source"]
    model, _, tools = copilot.sessions[0]
    assert model == "auto"
    # Only our own lookups: nothing of Copilot's that could touch this computer.
    assert tools["available_tools"]
    assert all(t.startswith("custom:") for t in tools["available_tools"])


def test_what_copilot_makes_up_is_not_shown(shop, copilot):
    copilot.script = lambda prompt, use: "[[node:function:py:gone.py#gone]] does it."
    a = asked(shop)
    assert a.mode == "offline" and "gone" not in a.answer_md


def test_copilot_may_put_an_answer_right_once(shop, copilot):
    found = []

    def script(prompt, use):
        if isinstance(prompt, dict):
            found.append(use("search_symbols", query="calculate_total")[0]["id"])
            return "It adds up the lines, then the tax."
        assert "cites no code" in prompt
        return f"[[node:{found[0]}]] adds up the lines, then the tax."

    copilot.script = script
    a = asked(shop)
    assert (a.mode, a.grounding) == ("model", "grounded")
    # One conversation, and what it had to put right.
    assert len(copilot.sessions) == 1 and len(copilot.prompts) == 2


def test_copilot_is_told_the_form_of_a_finding(shop, copilot, monkeypatch):
    path = "shop/payments.py"
    texts = {path: shop.sources[path].replace("total > ONLINE", "total >= ONLINE")}
    nothing = json.dumps({"findings": [], "reason": "Both refuse it.", "need": []})

    def script(prompt, use):
        # A finding as Copilot wrote them before it knew the form.
        loose = {"change": "One", "evidence": [{"quote": "total", "shows": "It"}]}
        if isinstance(prompt, dict):
            return json.dumps({"findings": [loose], "reason": "", "need": []})
        assert "does not fit the JSON schema" in prompt
        return nothing

    copilot.script = script
    found = detect(shop, texts)
    assert (found.status, found.reason) == ("none", "Both refuse it.")
    told = copilot.sessions[0][1]["content"]
    assert "JSON schema" in told and "first_line" in told


def test_an_answer_that_stays_wrong_is_not_asked_for_again(shop, copilot):
    copilot.script = lambda prompt, use: "[[node:function:py:gone.py#gone]] does it."
    assert asked(shop).mode == "offline"
    assert len(copilot.prompts) == 2
    assert "function:py:gone.py#gone" in copilot.prompts[1]


def test_lookups_run_out_and_mistakes_come_back_as_errors(shop, copilot, monkeypatch):
    monkeypatch.setenv("CODEATLAS_TOOL_LIMIT", "2")
    seen = []

    def script(prompt, use):
        seen.extend(use("get_node", id=i) for i in ("nowhere", "nowhere", "nowhere"))
        return ""

    copilot.script = script
    assert asked(shop).mode == "offline"
    assert "Unknown symbol" in seen[0]["error"] and "No lookups" in seen[2]["error"]


def test_a_model_of_copilot_can_be_named(shop, copilot, monkeypatch):
    monkeypatch.setenv("CODEATLAS_MODEL", "copilot/gpt-5")
    copilot.script = lambda prompt, use: ""
    asked(shop)
    assert copilot.sessions[0][0] == "gpt-5"


def test_without_the_sdk_the_offline_answer_stays(shop, copilot, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "copilot", None)
    a = asked(shop)
    assert a.mode == "offline" and a.answer_md
    assert "GitHub Copilot did not answer" in a.note
    assert "GitHub Copilot did not answer" in caplog.text


def test_copilot_explains_an_edit_from_its_findings(shop, copilot):
    path = "shop/pricing.py"
    text = shop.sources[path].replace("TAX_RATE = 0.2", "TAX_RATE = 0.3")
    a = analyse(shop, [Draft(path=path, text=text)], "")
    copilot.script = lambda rows, use: json.dumps(
        [
            {"text": "`TAX_RATE` has another value.", "cites": [1]},
            {"text": "It breaks send_newsletter.", "cites": [1]},
        ]
    )
    assert wording.destination() == "GitHub Copilot"
    # Without consent nothing is sent.
    assert wording.explanation(a, False).mode == "offline" and not copilot.sessions
    told = wording.explanation(a, True)
    assert (told.mode, told.model) == ("model", "GitHub Copilot")
    assert [c.text for c in told.claims] == ["`TAX_RATE` has another value."]
    # It gets the findings, and no tools at all.
    assert copilot.sessions[0][2]["available_tools"] == []
    assert "find_order" not in copilot.prompt


def test_a_visitors_own_copilot_comes_before_the_model_of_the_site(
    shop, copilot, monkeypatch
):
    monkeypatch.setenv("CODEATLAS_MODEL", "groq/some-model")
    # Whoever did not sign in is answered by the model that the site pays for.
    assert github_copilot.model() == "groq/some-model" and not github_copilot.chosen()
    signed_in = github_copilot.visitor.set("visitors-token")
    monkeypatch.setattr(github_copilot, "fetch", lambda: None)
    try:
        copilot.script = lambda prompt, use: "[[node:function:py:gone.py#gone]]"
        assert github_copilot.chosen()
        asked(shop)
    finally:
        github_copilot.visitor.reset(signed_in)
    assert copilot.account["token"] == "visitors-token"


def test_a_program_that_does_not_start_is_fetched_once_more(monkeypatch, tmp_path):
    kept = tmp_path / "runtime"
    kept.mkdir()
    monkeypatch.setenv("COPILOT_CLI_EXTRACT_DIR", str(kept))
    fetched, asked = [], []

    def ask(*question):
        asked.append(question)
        if len(asked) == 1:
            raise OSError(28, "No space left on device")
        return "Yes"

    monkeypatch.setattr(github_copilot, "fetch", lambda: fetched.append(kept.exists()))
    monkeypatch.setattr(github_copilot, "asked", ask)
    signed_in = github_copilot.visitor.set("visitors-token")
    try:
        assert github_copilot.talk("Be brief.", "Are you there?") == "Yes"
    finally:
        github_copilot.visitor.reset(signed_in)
    # What was there made room before the second try.
    assert fetched == [True, False] and len(asked) == 2


def package(folder):
    """What GitHub publishes, in small: the program, its large file and things unused."""
    from copilot import _cli_version as sdk

    library = Path(tree_sitter._binding.__file__).read_bytes()
    name = sdk.get_release_asset_name(sdk.CLI_VERSION)
    there = folder / f"v{sdk.CLI_VERSION}"
    there.mkdir(parents=True)
    with tarfile.open(there / name, "w:gz") as made:
        for path, data in {
            f"prebuilds/{sdk.get_runtime_platform()}/copilot-runtime": b"program",
            f"prebuilds/{sdk.get_runtime_platform()}/runtime.node": library,
            "plugins/browser/large": b"never used here",
        }.items():
            entry = tarfile.TarInfo("package/" + path)
            entry.size, entry.mode = len(data), 0o755
            made.addfile(entry, io.BytesIO(data))
    digest = hashlib.sha256((there / name).read_bytes()).hexdigest()
    (there / "SHA256SUMS.txt").write_text(f"{digest}  {name}\n")
    return folder.as_uri(), library


@pytest.mark.parametrize("room", [10**12, 0])
def test_the_program_goes_to_memory_where_the_disk_is_full(room, monkeypatch, tmp_path):
    if not room and not hasattr(os, "memfd_create"):
        pytest.skip("Only Linux keeps a file in memory")
    address, library = package(tmp_path / "published")
    monkeypatch.setenv("COPILOT_CLI_DOWNLOAD_BASE_URL", address)
    monkeypatch.setenv("COPILOT_CLI_EXTRACT_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(github_copilot, "free", lambda: room)
    monkeypatch.setattr(github_copilot, "fetched", set())
    try:
        github_copilot.fetch()
        assert github_copilot.fetched
        found = {p.name: p for p in (tmp_path / "runtime").rglob("*") if p.is_file()}
        assert "copilot-runtime" in found and "large" not in found
        large = found["runtime.node"]
        assert large.is_symlink() is (not room) and large.read_bytes() == library
        # Another process can run code from it, as the program does.
        load = f"import ctypes; ctypes.CDLL({str(large)!r})"
        assert subprocess.run([sys.executable, "-c", load]).returncode == 0
    finally:
        github_copilot.discard()
    assert not (tmp_path / "runtime").exists() and not github_copilot.held


def test_a_full_disk_is_said_and_not_filled_further(monkeypatch, tmp_path):
    monkeypatch.setenv("COPILOT_CLI_EXTRACT_DIR", str(tmp_path / "runtime"))
    monkeypatch.setattr(github_copilot, "fetched", set())
    full = "OSError: [Errno 28] No space left on device"
    monkeypatch.setattr(github_copilot, "unpacked", lambda address: full)
    with pytest.raises(OSError) as said:
        github_copilot.fetch()
    assert said.value.errno == 28 and not github_copilot.fetched
    # Any other reason is left to the SDK, which tries by itself.
    monkeypatch.setattr(github_copilot, "unpacked", lambda address: "no network")
    github_copilot.fetch()
    assert not github_copilot.fetched
