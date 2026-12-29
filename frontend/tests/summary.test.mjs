/** What the summary at the top of AI Impact says, for each way an edit can turn out. */
import assert from "node:assert/strict";
import test from "node:test";
import { loader, render } from "./render.mjs";

const load = loader({
  "components/Account": { OfferCopilot: () => null },
  "lib/client": { api: {} },
  "lib/assistant": { useKnownModel: () => "test/model", modelChanged() {} },
});
const { affected, broken, fixing, predicted, preferred } = load("lib/summary");
const { default: Summary } = load("views/impact/Summary");

const analysis = (more = {}) => ({
  complete: true,
  measured: "whole",
  covers: ["feed.py"],
  syntax: { errors: [], unchecked: [] },
  edits: [{ path: "feed.py", quiet: false }],
  changes: [],
  files: [],
  workflows: [],
  breaks: [],
  unsettled: [],
  unloaded: [],
  stopped: [],
  tests: [],
  reach: { downstream: 0, total: 9, edited: 1 },
  risk: { score: 1, level: "Low" },
  report: { test_count: 0 },
  ...more,
});
/** `refresh` was deleted, and server.py imports it. */
const deleted = analysis({
  breaks: [
    {
      id: "b",
      by: "server",
      path: "server.py",
      line: 7,
      version: "original",
      asks: "refresh",
      text: "refresh is not defined any more",
      sure: true,
    },
  ],
  unloaded: [
    {
      path: "server.py",
      loads: "feed.py",
      line: 7,
      text: "import refresh",
      steps: 1,
    },
    { path: "test_server.py", loads: "server.py", line: 1, text: "", steps: 2 },
  ],
  workflows: [
    { entry: { name: "GET /health" }, unloaded: "server.py", broken: true },
  ],
  tests: [
    {
      place: { name: "test_health", path: "test_server.py", line: 4 },
      trace: [],
    },
  ],
  report: { test_count: 3 },
});
const finding = {
  change: "The server does not start",
  trigger: "Starting `server.py`",
  before: "It listens",
  after: "ImportError",
  doubts: [],
  recommended_test: {
    name: "test_start",
    existing: false,
    input: "import server",
    before: "No error",
    after: "ImportError",
    why: "",
  },
};
const answered = (more = {}) => ({
  status: "findings",
  revision: 4,
  findings: [finding],
  versus: { questions: [], breaks: 0, both: 0, agree: 0 },
  ...more,
});
const idle = { can: true, tone: "", says: "" };
const show = (more = {}) =>
  render(Summary, {
    a: deleted,
    syntax: { errors: [], unchecked: [] },
    model: "test/model",
    agreed: true,
    agree() {},
    detecting: idle,
    mending: idle,
    asking: false,
    writing: false,
    unanswered: "",
    outdated: false,
    ask() {},
    correct() {},
    use() {},
    go() {},
    ...more,
  });
const HARMLESS = /no change|nothing was found|still fits/i;

test("what is broken is shown before the AI is asked", () => {
  const { text } = show();
  assert.match(text, /What is broken Static analysis/);
  assert.match(
    text,
    /2 files cannot load any more: server\.py and test_server\.py/,
  );
  assert.match(text, /1 use of the edited code does not fit any more/);
  // It is in a file that does not load, so it is certain.
  assert.match(text, /GET \/health cannot start\./);
  assert.match(text, /server\.py:7 Cannot load: import refresh/);
  assert.match(
    text,
    /for which input AI prediction The AI was not asked yet\./,
  );
  assert.doesNotMatch(text, HARMLESS);
  // Nothing goes out before that is agreed to, and it says to whom.
  const before = show({ agreed: false, detecting: { ...idle, can: false } });
  assert.match(before.text, /Nothing has been sent/);
  assert.match(before.text, /send the edited code.* to test\/model/);
  assert.match(before.html, /disabled=""[^>]*>Detect impact with AI/);
});

test("each part says who says it", () => {
  const { text } = show({ answer: answered() });
  for (const part of [
    /What is broken Static analysis/,
    /What will go wrong, and for which input AI prediction 1 change/,
    /Input Starting server\.py Before It listens Your edit ImportError/,
    /How to test it AI prediction The AI found no test that tries this, and suggests writing one: test_start Input import server/,
    /Static analysis Run this test first: test_health Its file cannot load/,
    /2 more tests/,
    /How to fix it AI prediction/,
  ])
    assert.match(text, part);
});

test("an edit that breaks something is never called harmless", () => {
  const none = answered({
    status: "none",
    findings: [],
    reason: "Same values",
  });
  const unclear = answered({ status: "unclear", findings: [] });
  const rejected = answered({ status: "rejected", findings: [] });
  for (const answer of [undefined, none, unclear, rejected]) {
    const { text } = show({ answer });
    assert.doesNotMatch(text, HARMLESS);
    assert.match(text, /cannot load any more/);
  }
  assert.match(
    show({ answer: none }).text,
    /The AI did not see what is broken\. Go by what is broken above/,
  );
  assert.match(show({ answer: unclear }).text, /The AI could not tell\. Go by/);
  // A server that could not answer says nothing about the edit.
  const { text } = show({ unanswered: "It took too long." });
  assert.match(
    text,
    /The AI did not answer\. It took too long\. That says nothing/,
  );
  // Nor is an answer about an earlier draft taken for one about this.
  assert.match(show({ outdated: true }).text, /was not asked about this draft/);
});

test("not being able to tell is no all-clear either", () => {
  const now = { model: "m", agreed: true, broken: false };
  const said = (answer) => predicted({ ...now, answer }).says;
  assert.match(said(answered({ status: "unclear", findings: [] })), /not mean/);
  assert.match(
    said(answered({ status: "rejected", findings: [] })),
    /not mean/,
  );
  assert.match(
    said(answered({ status: "none", findings: [] })),
    /expects no change in behaviour\. That is its opinion and no proof/,
  );
  assert.match(predicted({ ...now, model: "" }).says, /no AI model is set up/);
});

test("nothing is said to be broken only once that was looked up", () => {
  assert.equal(broken({}).tone, "wait");
  assert.match(broken({ waits: true }).says, /Press “Analyze changes”/);
  assert.match(broken({ failed: "x" }).says, /what is broken is not known/);
  assert.equal(broken({ a: analysis() }).tone, "good");
  const open = broken({ a: analysis({ complete: false }) });
  assert.equal(open.tone, "unsure");
  assert.match(open.says, /not everything could be checked/);
  // A syntax error is known before the analysis is.
  const errors = [{ path: "feed.py", line: 3, text: "Never closed" }];
  const wrong = broken({ syntax: { errors } });
  assert.equal(wrong.tone, "bad");
  assert.deepEqual(wrong.spots[0].line, 3);
});

const ruled = {
  side: "rules",
  kind: "broken",
  says: "Go by the static analysis for this edit.",
  why: "1 use of this code no longer fits.",
  record: ["Measured with 5 edits like this to large projects."],
};
const open = {
  side: "model",
  kind: "behaviour",
  says: "Ask the AI about this edit.",
  why: "Every known use still fits.",
  record: [],
};

test("the summary begins with whom to go by for this edit", () => {
  const { text } = show({ a: { ...deleted, prefer: ruled } });
  assert.match(
    text,
    /^ ?Summary of your edit Which answer to go by Static analysis Go by the static analysis for this edit\. 1 use of this code no longer fits\. How often each was right about edits like this Measured with 5 edits .* What is broken/,
  );
  // Once the AI has answered, what the server makes of both answers counts.
  const by = { ...open, says: "Go by the AI for this edit." };
  const both = answered({ versus: { questions: [], prefer: by } });
  const told = show({ a: { ...deleted, prefer: ruled }, answer: both }).text;
  assert.match(told, /Which answer to go by AI Go by the AI for this edit\./);
  // An answer that is being asked for again decides nothing.
  const now = show({
    a: { ...deleted, prefer: ruled },
    answer: both,
    asking: true,
  });
  assert.match(now.text, /Which answer to go by Static analysis/);
  assert.doesNotMatch(show().text, /Which answer to go by/);
});

test("nobody is sent to an AI that is not there, or that had no answer", () => {
  const a = analysis({ prefer: open });
  assert.equal(preferred(a, undefined, "m").says, open.says);
  // Whether one is set up is not known yet.
  assert.equal(preferred(a, undefined, undefined).says, open.says);
  const none = preferred(a, undefined, "");
  assert.equal(none.side, "neither");
  assert.match(none.why, /no AI model is set up here/);
  const refused = answered({ status: "rejected", findings: [], versus: null });
  assert.match(preferred(a, refused, "m").says, /^Neither can tell/);
  assert.equal(preferred({ ...a, prefer: ruled }, refused, "m").side, "rules");
});

test("only a fix that was checked is offered", () => {
  const repair = {
    title: "Put refresh back",
    why: "",
    files: [
      {
        path: "feed.py",
        original: true,
        rows: [{ kind: "in", line: 9, text: "x" }],
      },
    ],
  };
  const fix = {
    status: "answered",
    repairs: [repair],
    rejected: ["Y breaks it"],
  };
  const { text } = show({ fix });
  assert.match(text, /1 checked fix\. .* every known use fits\./);
  assert.match(text, /1 suggestion did not pass and is not offered/);
  assert.match(text, /Put refresh back ✓ Checked by CodeAtlas/);
  assert.match(text, /Use this code/);
  const out = show({ fix: { ...fix, repairs: [] } }).text;
  assert.match(out, /did not pass the checks, so it is not offered/);
  assert.doesNotMatch(out, /Use this code/);
  assert.match(fixing({ repairs: [] }, true).says, /something is still broken/);
  assert.match(fixing({ repairs: [] }, false).says, /nothing to correct/);
  // A language without a parser here: it does not claim more than it checked.
  const unchecked = [{ path: "feed.py", why: "No parser" }];
  assert.match(
    fixing({ ...fix, syntax: { unchecked } }, true).says,
    /every known use fits, but its syntax could not be confirmed/,
  );
});

test("a project without tests is told so, and is offered to have one written", () => {
  const a = analysis({ project_tests: 0 });
  const { text } = show({ a, answer: answered(), prove() {} });
  assert.match(text, /This project has no tests yet, so there is none to run/);
  assert.match(text, /suggests writing one: test_start/);
  assert.match(text, /Write this test with AI/);
  assert.match(text, /names of the packages/);
});

test("nothing is written before the reader agreed", () => {
  const { html, text } = show({
    answer: answered(),
    agreed: false,
    prove() {},
  });
  assert.match(html, /<button disabled=""[^>]*>Write this test with AI/);
  assert.match(text, /Agree above to send the code first/);
});

test("a written test is shown as not run, with where it goes and how to run it", () => {
  const { text } = show({
    answer: answered(),
    prove() {},
    test: {
      status: "answered",
      path: "tests/test_start.py",
      code: "def test_start(): assert True",
      shows: "The server starts",
      run: "python -m pytest tests/test_start.py",
      install: "python -m pip install pytest",
      assumes: ["The port is free"],
      reaches: false,
      model: "test/model",
      seconds: 2,
    },
  });
  assert.match(text, /The test, not run yet\. The server starts/);
  assert.match(text, /new file tests\/test_start\.py/);
  assert.match(
    text,
    /pip install pytest .* python -m pytest tests\/test_start\.py/,
  );
  assert.match(text, /pass with the original code and fail with your edit/);
  assert.match(text, /took it for granted: The port is free/);
  assert.match(text, /No way to the edited code itself was found/);
  assert.match(text, /Write another one/);
});

test("a test that did not hold up is not shown", () => {
  const { text } = show({
    answer: answered(),
    prove() {},
    test: {
      status: "rejected",
      code: "",
      note: "What the AI wrote did not hold up, so it is not shown.",
      rejected: ["it checks nothing"],
    },
  });
  assert.match(text, /did not hold up, so it is not shown/);
  assert.match(text, /it checks nothing/);
  assert.doesNotMatch(text, /Copy the test/);
});

test("the last lines say it in simple words", () => {
  const plain = "Somebody pays 5000. That worked before. Now it is refused.";
  const f = {
    change: "The limit moved",
    trigger: "total is 5000",
    before: "It is taken.",
    after: "ValueError",
    doubts: [],
    recommended_test: {
      name: "t",
      existing: false,
      input: "5000",
      why: "",
      before: "",
      after: "",
    },
    evidence: [],
    call_path: [],
    unknowns: [],
    affected_workflow: "POST /orders",
  };
  const said = (more) =>
    show({ answer: answered({ findings: [f], ...more }) }).text;
  assert.match(
    said({ in_short: plain }),
    /ValueError.*In simple words: Somebody pays 5000\. That worked/,
  );
  // Without words of its own, the rows above are told in one breath.
  assert.match(
    said({ in_short: "" }),
    /What makes the difference: total is 5000\. Before your edit: It is taken\. Now: ValueError\./,
  );
  assert.doesNotMatch(show().text, /In simple words/);
});

test("every other file that the edit gets to is named once, with the line", () => {
  const { text } = show();
  assert.match(text, /Which other files are affected/);
  assert.match(text, /2 other files are affected or may be/);
  assert.match(
    text,
    /Cannot load any more \(2\) server\.py:7 It loads feed\.py/,
  );
  assert.match(
    text,
    /test_server\.py:1 It loads server\.py, which cannot load/,
  );
  const felt = (path, relation, role = "code") => ({
    path,
    relation,
    role,
    why: relation + " use",
    trace: [{ path, line: 3, version: "original" }],
  });
  const files = [
    felt("feed.py", "broken"),
    felt("server.py", "broken"),
    felt("far.py", "indirect"),
    felt("near.py", "direct"),
    felt("test_far.py", "indirect", "test"),
  ];
  const importers = [felt("idle.py", "import")];
  // The edited file is no other file, and one that cannot load is named as that.
  const { says, groups } = affected({ ...deleted, files, importers });
  assert.match(says, /^5 other files are affected or may be, 1 of them a test/);
  assert.deepEqual(
    groups.map((g) => g.files.map((f) => f.path).join()),
    ["server.py,test_server.py", "near.py", "far.py,test_far.py", "idle.py"],
  );
  // One that only loads the edited file is not called affected.
  const quiet = affected(analysis({ importers }));
  assert.match(quiet.says, /^No other file was found that uses the code/);
  assert.equal(quiet.groups.length, 1);
  assert.match(affected(analysis({ complete: false })).says, /not all of it/);
  assert.equal(affected(undefined).says, "");
});

test("a long list of files is opened with a button", () => {
  const files = Array.from({ length: 9 }, (_, i) => ({
    path: `f${i}.py`,
    relation: "direct",
    role: "code",
    why: "uses it",
    trace: [],
  }));
  const { text } = show({ a: analysis({ files }) });
  assert.match(
    text,
    /9 other files.*directly \(9\).*f5\.py:1.*Show all 9 files/,
  );
  assert.doesNotMatch(text, /f6\.py/);
});
