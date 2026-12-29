import assert from "node:assert/strict";
import test from "node:test";
import { loader, render } from "./render.mjs";

const load = loader({
  "components/Account": { OfferCopilot: () => null },
  "lib/client": { api: {} },
  "lib/assistant": { useKnownModel: () => "test/model", modelChanged() {} },
});
const { about, progress } = load("lib/syntax");
const { standing, mending } = load("lib/detection");
const { Broken, Earlier } = load("views/impact/Broken");
const { Mended } = load("views/impact/Mend");
const { default: Compared } = load("views/impact/Compared");
const { default: Findings } = load("views/impact/Findings");
const { default: Detect, Prediction } = load("views/impact/Detect");
const { default: LowerPanel } = load("views/impact/LowerPanel");

const ENGINE = "indexing/engine.py";
const HEADLINE =
  "Analysis incomplete — fix the syntax error in engine.py at line 35";
const syntax = {
  revision: 4,
  headline: HEADLINE,
  unchecked: [],
  errors: [
    {
      path: ENGINE,
      line: 35,
      column: 5,
      text: "Unterminated string literal (detected at line 35)",
      parser: "Python 3.12",
      source: '    "',
      certain: true,
    },
  ],
};
const step = (path) => ({
  source: { name: "listed", path: ENGINE, line: 900, version: "original" },
  target: { name: "files", path, line: 3 },
  spreads: "is called by",
  kind: "CALLS",
  version: "original",
  path,
  line: 5,
  snippet: "",
  confidence: 1,
  resolution: "exact",
});
const file = (path, estimate) => ({
  path,
  estimate,
  role: "code",
  relation: "direct",
  edited: false,
  confidence: 100,
  factors: [],
  why: "It calls it",
  symbols: [],
  trace: [step(path)],
});
/** What the server answers. The numbers of a missing answer are zeros, as they come. */
const analysis = (changes = {}) => ({
  revision: 4,
  complete: true,
  measured: "whole",
  covers: [ENGINE],
  syntax: { revision: 4, errors: [], unchecked: [], headline: "" },
  last_readable: null,
  edits: [{ path: ENGINE, added: 1, removed: 1, quiet: false, problem: "" }],
  changes: [],
  files: [],
  importers: [],
  workflows: [],
  breaks: [],
  resolved: [],
  unsettled: [],
  tests: [],
  unknowns: [],
  reach: {
    percent: 0,
    files: 0,
    edited: 1,
    downstream: 0,
    tests: 0,
    total: 305,
    importers: 0,
  },
  risk: { score: 30, level: "Medium", parts: [], provisional: "" },
  explanation: { mode: "offline", model: "", claims: [], note: "" },
  report: { test_count: 0, checks: [], tests: [] },
  ...changes,
});
const invalid = analysis({
  complete: false,
  measured: "none",
  covers: [],
  syntax,
  edits: [
    {
      path: ENGINE,
      added: 1,
      removed: 1,
      quiet: false,
      problem: "Unterminated",
    },
  ],
  risk: {
    score: 42,
    level: "High",
    parts: [],
    provisional: "engine.py cannot be read",
  },
  // api.py imports the broken file, and test_api.py imports api.py.
  stopped: [
    { path: "api.py", loads: ENGINE, line: 1, text: "import engine", steps: 1 },
    { path: "test_api.py", loads: "api.py", line: 1, text: "", steps: 2 },
  ],
  way_back: {
    title: "Put back the lines as they were",
    why: "The text before your edit could be parsed",
    files: [
      {
        path: ENGINE,
        text: "",
        original: true,
        rows: [
          { kind: "out", line: 35, text: '    "' },
          { kind: "in", line: 35, text: '    "site-packages",' },
        ],
      },
    ],
  },
  last_readable: {
    files: [file("api.py", 60)],
    tests: [
      {
        place: { id: "t", name: "test_files", path: "test_api.py", line: 4 },
        trace: [],
      },
    ],
    test_count: 214,
  },
});
const mixed = analysis({
  complete: false,
  measured: "part",
  covers: ["shop/payments.py"],
  syntax,
  files: [file("orders.py", 60)],
  reach: { ...analysis().reach, downstream: 1 },
  risk: {
    score: 60,
    level: "High",
    parts: [],
    provisional: "engine.py cannot be read",
  },
});
const show = (a) =>
  render(Findings, {
    a,
    before: new Set(),
    past: [12, 30],
    chosen: "",
    choose() {},
    go() {},
    model: "test/model",
    asking: false,
    ask() {},
  }).text;
const ALL_CLEAR =
  /\b0 of 305|No other file affected|Nothing was found that no longer fits|No other file was found|None needed|changes nothing that runs/;

const draftsOf = (paths, tick = 4) => ({
  repo: "r",
  tick,
  edited: () => paths.map((path) => ({ path })),
});
const panel = (paths, found, a) =>
  render(Detect, {
    a: a && analysis(a),
    drafts: draftsOf(paths),
    go() {},
    found() {},
    learn() {},
    syntax: found,
    layout: (p) => [p.summary, p.answer, p.compared, p.conclusion],
  });
const answer = {
  status: "findings",
  revision: 3,
  model: "test/model",
  covers: [ENGINE],
  syntax: { errors: [] },
  findings: [
    {
      change: "The folder is indexed",
      trigger: "A folder site-packages",
      affected_workflow: "listed",
      before: "Left out",
      after: "Read",
      call_path: [],
      evidence: [],
      recommended_test: {
        name: "test_it",
        existing: false,
        input: "x",
        why: "y",
        before: "a",
        after: "b",
      },
      unknowns: ["Whether Git ignores the folder"],
      doubts: [],
    },
  ],
  rejected: [],
  sent: [],
  requests: 1,
  seconds: 2,
};

test("a draft that cannot be parsed has real numbers, not zeros or unknowns", () => {
  const said = show(invalid);
  assert.doesNotMatch(said, ALL_CLEAR);
  assert.doesNotMatch(said, /Unknown|unknown|not known|Not known|provisional/);
  // What imports a file that cannot be parsed cannot load, and that is certain.
  assert.match(
    said,
    /2 of 305 Files it could affect 2 cannot load without engine\.py/,
  );
  assert.match(said, /100% Highest impact score api\.py cannot load/);
  assert.match(said, /High until repaired/);
  assert.match(said, /Cannot load until it is repaired \(2\)/);
  // The way back that needs no AI is offered, and says that a parser read it.
  assert.match(
    said,
    /Repair without AI Put back the lines as they were ✓ Parsed/,
  );
  // A score without the edit in it is not set beside the earlier ones.
  assert.doesNotMatch(said, /before: 12|Risk as you edited/);
});

test("if only CodeAtlas could not follow a file, nothing is said to be certain", () => {
  const errors = [{ ...syntax.errors[0], certain: false }];
  const said = show({
    ...invalid,
    syntax: { ...syntax, errors },
    stopped: [],
    way_back: null,
  });
  assert.match(said, /Unknown Files it could affect Not counted while engine/);
  assert.match(said, /High, provisional/);
  assert.doesNotMatch(said, /cannot load|until repaired/);
});

test("known tests are kept apart from tests that reach the draft", () => {
  const said = show(invalid);
  assert.match(said, /Tests to run once it is repaired \(214\) test_files/);
  assert.match(said, /What uses the code you edited Before the syntax error/);
  // This stood under "No existing test reaches this edit."
  assert.doesNotMatch(said, /No existing test|more reach it|run first/);
  const odd = show(
    analysis({ report: { test_count: 211, checks: [], tests: [] } }),
  );
  assert.match(odd, /211 tests are linked with the edited code, but no way/);
  assert.doesNotMatch(odd, /No existing test|more reach it/);
});

test("the place of the error can be clicked, and is named once", () => {
  const { html, text } = render(Broken, { syntax, go() {} });
  assert.ok(text.includes(HEADLINE));
  assert.match(
    html,
    /<button class="where">indexing\/engine\.py:35:5<\/button>/,
  );
  assert.match(
    text,
    /Unterminated string literal.*Confirmed by a parser: Python 3\.12/,
  );
  // The box stands above both answers, so neither repeats it.
  assert.ok(!panel([ENGINE], syntax).text.includes(HEADLINE));
  assert.ok(!show(invalid).includes(HEADLINE));
});

test("code that cannot run can be corrected and asked about", () => {
  const { html, text } = panel([ENGINE], syntax);
  assert.match(html, /<button class="primary" disabled=""[^>]*>Fix with AI/);
  assert.match(text, /Detect impact with AI/);
  assert.doesNotMatch(text, /unknown|not known/i);
  assert.match(text, /This code cannot run yet, and the AI can correct it/);
  // It says what it sends, and to whom, and sends nothing before that is agreed to.
  assert.match(text, /send the edited code.* to test\/model/);
  assert.match(text, /Nothing has been sent/);
  // Its impact can be asked for as well, once that was agreed to.
  const now = { edited: 1, broken: 1, agreed: true, tick: 4 };
  for (const model of ["", undefined])
    assert.ok(!standing({ ...now, model }).can);
  assert.ok(standing({ ...now, model: "test/model" }).can);
  assert.ok(!standing({ ...now, model: "test/model", agreed: false }).can);
  assert.ok(mending({ ...now, model: "test/model" }).can);
  assert.ok(!mending({ ...now, model: "test/model", agreed: false }).can);
  assert.ok(
    !mending({ ...now, model: "test/model", edited: 0, broken: 0 }).can,
  );
  const without = mending({ ...now, model: "" });
  assert.ok(!without.can && /no AI model/i.test(without.says));
});

test("a draft that can be parsed can be asked about", () => {
  const { text } = panel([ENGINE], { revision: 4, errors: [], unchecked: [] });
  assert.doesNotMatch(text, /incomplete|syntax/i);
  assert.match(text, /send the edited code/);
  assert.ok(
    standing({ model: "m", edited: 1, broken: 0, agreed: true, tick: 4 }).can,
  );
});

test("an earlier prediction is not shown as one about a broken draft", () => {
  const props = { of: answer, tick: 4, go() {} };
  const { html, text } = render(Prediction, { ...props, broken: true });
  assert.match(html, /^<details class="earlier"><summary>/);
  assert.match(
    text,
    /Earlier prediction, about draft revision 3\. It is not about the draft that you see/,
  );
  // The findings of the static preview are put away in the same manner.
  const rules = { says: "Last readable version of your draft, revision 3" };
  const kept = { ...rules, children: "89 of 314" };
  assert.match(
    render(Earlier, { ...kept, hide: true }).html,
    /^<details class="earlier"><summary>Last readable version of your draft/,
  );
  assert.equal(render(Earlier, { ...kept, hide: false }).html, "89 of 314");
  const old = render(Prediction, { ...props, broken: false });
  assert.match(old.html, /report-stale/);
  assert.match(old.text, /Out of date/);
  const now = render(Prediction, { ...props, tick: 3, broken: false });
  assert.doesNotMatch(now.html, /report-stale|earlier/);
});

test("what a parser said about another revision is not used", () => {
  assert.equal(about(syntax, 4), syntax);
  // Neither an old error for a repaired draft, nor an old all-clear for a broken one.
  assert.equal(about(syntax, 5), undefined);
  assert.equal(about(undefined, 4), undefined);
});

test("a valid edit keeps its findings, and says that it is only a part", () => {
  const said = show(mixed);
  assert.doesNotMatch(said, ALL_CLEAR);
  assert.match(said, /60% Highest impact score orders\.py, from payments\.py/);
  assert.match(
    said,
    /Affected files \(1 so far\) These follow from the edits to payments\.py only/,
  );
  assert.match(said, /60% orders\.py/);
  const both = panel(["shop/payments.py", ENGINE], syntax);
  assert.match(both.text, /Detect impact with AI/);
  const part = { ...answer, revision: 4, covers: ["shop/payments.py"], syntax };
  const { text } = render(Prediction, {
    of: part,
    tick: 4,
    broken: true,
    go() {},
  });
  assert.match(
    text,
    /engine\.py has a syntax error, which the static analysis found.*was not told where/,
  );
});

test("the baseline comes back with the original line", () => {
  const said = show(analysis());
  assert.match(said, /0 of 305 Files it could affect/);
  assert.match(said, /Medium · before: 12/);
  assert.doesNotMatch(said, /provisional|Unknown|last readable|Incomplete/);
});

test("a preview is complete, incomplete or failed", () => {
  const now = {
    edited: 1,
    auto: true,
    busy: false,
    failed: "",
    syntax: undefined,
  };
  const is = (more) => progress({ ...now, ...more }).status;
  assert.equal(is({ answer: { complete: true } }), "complete");
  assert.equal(is({ answer: { complete: false } }), "incomplete");
  assert.equal(is({ failed: "The server did not answer" }), "failed");
  assert.equal(is({ busy: true }), "checking");
  // The parser is heard first, also when the preview is off, late or failed.
  for (const more of [{ auto: false }, { busy: true }, { failed: "x" }])
    assert.equal(is({ ...more, syntax }), "incomplete");
  assert.equal(is({ auto: false }), "outdated");
  assert.equal(is({ edited: 0, syntax }), "none");
});

test("a language without a syntax check says so", () => {
  const why = "CodeAtlas has no syntax check for .cbl files";
  const { text } = panel(["PAY.cbl"], {
    revision: 4,
    errors: [],
    unchecked: [{ path: "PAY.cbl", why }],
  });
  assert.ok(text.includes("Syntax not confirmed. PAY.cbl: " + why));
});

const repair = {
  title: "Put the folder `site-packages` back",
  why: "It keeps installed packages out",
  best: true,
  left: [],
  files: [
    {
      path: ENGINE,
      text: "",
      original: true,
      rows: [
        { kind: "same", line: 34, text: '    "node_modules",' },
        { kind: "out", line: 35, text: '    "' },
        { kind: "in", line: 35, text: '    "site-packages",' },
      ],
    },
  ],
};
const mended = {
  status: "answered",
  revision: 4,
  model: "test/model",
  answered_by: "m-1",
  syntax,
  what_changed: "The edit took `site-packages` out and left a quote.",
  problem: "The quote is never closed.",
  affected: [
    {
      path: "api.py",
      version: "original",
      line: 5,
      last: 5,
      quote: "return listed(root)",
      shows: "It cannot load",
    },
  ],
  repairs: [repair],
  rejected: [],
  sent: [],
  requests: 1,
  seconds: 2,
};

test("a correction says what was changed and shows the corrected code", () => {
  const { html, text } = render(Mended, { of: mended, use() {}, go() {} });
  assert.match(text, /What your edit did The edit took site-packages out/);
  assert.match(text, /What is wrong with it The quote is never closed/);
  assert.match(text, /What it breaks as it is now It cannot load .*api\.py:5/);
  assert.match(text, /✓ Parsed, and every known use fits/);
  assert.match(html, /<span class="out">.*<\/span><span class="in">/s);
  assert.match(html, /<button class="primary">Use this code<\/button>/);
  assert.match(text, /By test\/model \(m-1\) in 2 s\. .*Nothing was run/);
});

test("code that did not hold up is not offered", () => {
  const { html, text } = render(Mended, {
    of: { ...mended, repairs: [], rejected: ["“Close it” leaves this: x"] },
    use() {},
    go() {},
  });
  assert.match(
    text,
    /did not hold up when it was checked, so it is not offered/,
  );
  assert.match(text, /1 suggestion left out “Close it” leaves this: x/);
  assert.doesNotMatch(html, /Use this code/);
  const blind = {
    ...syntax,
    errors: [],
    unchecked: [{ path: ENGINE, why: "" }],
  };
  const doubt = render(Mended, {
    of: { ...mended, syntax: blind },
    use() {},
    go() {},
  });
  assert.match(doubt.text, /syntax not confirmed/);
});

test("the AI and the static analysis stand side by side", () => {
  const question = {
    asks: "Does anything behave differently?",
    model: { says: "No. The values are the same.", places: [], right: null },
    rules: { says: "The code of pay did.", places: [], right: null },
    verdict: "differ",
    why: "The rules count every change of the code.",
    ran: "",
  };
  const of = { questions: [question], both: 1, agree: 0 };
  const shown = (more) =>
    render(Compared, { of: { ...of, ...more }, stale: false, go() {} }).text;
  const said = shown({});
  assert.match(said, /They agree on 0 of the 1 questions? that both answer/);
  assert.match(
    said,
    /Different answers AI No\. .* Static analysis The code of pay/,
  );
  // Nobody is called right where nobody ran the code.
  assert.doesNotMatch(said, /✓ Right|✗ Wrong|When it was run/);
  const run = {
    ...question,
    model: { ...question.model, right: true },
    rules: { ...question.rules, right: false },
    ran: "No. All 25 inputs that were tried gave the same.",
  };
  const known = shown({ questions: [run], known: { id: "x" } });
  assert.match(known, /The AI got 1 of 1 right, the static analysis 0 of 1/);
  assert.match(
    known,
    /AI ✓ Right .* Static analysis ✗ Wrong .*When it was run: No/,
  );
  const none = render(Compared, { stale: false, go() {} }).text;
  assert.match(none, /When the AI has answered, its answer stands here beside/);
  // The last word is which of them to go by, and what that rests on.
  const prefer = {
    side: "model",
    kind: "behaviour",
    says: "Go by the AI for this edit.",
    why: "Only the AI followed the values.",
    record: [
      "Knows whether anything changes: static analysis 36 of 49, AI 46 of 49.",
    ],
  };
  const last = panel([ENGINE], undefined, { prefer }).text;
  assert.match(
    last,
    /Conclusion: which is more reliable for this edit AI Go by the AI for this edit\. Only .* What this rests on Knows whether .* 46 of 49\. $/,
  );
});

test("a call that nobody makes is no change in this project", () => {
  const of = {
    ...answer,
    status: "none",
    findings: [],
    outside: answer.findings,
    reason: "",
  };
  const { text } = render(Prediction, { of, tick: 3, broken: false, go() {} });
  assert.match(text, /Nothing in this project behaves differently/);
  assert.match(text, /Matters only to code outside this project \(1\)/);
});

test("not being able to tell is never shown as no change", () => {
  const props = { tick: 3, broken: false, go() {} };
  const said = (more) =>
    render(Prediction, {
      ...props,
      of: { ...answer, findings: [], reason: "No caller is shown.", ...more },
    }).text;
  const versus = { questions: [], breaks: 9, both: 0, agree: 0 };
  const unclear = said({ status: "unclear", versus });
  assert.match(unclear, /The AI could not tell what this edit changes\./);
  assert.match(unclear, /9 uses of this code no longer fit\. Go by that/);
  assert.doesNotMatch(unclear, /no change|same/);
  // Nor is a model that saw nothing believed over uses that no longer fit.
  const missed = said({ status: "none", versus });
  assert.match(
    missed,
    /This edit breaks something, although the AI saw no change/,
  );
  assert.doesNotMatch(missed, /The model reports no change/);
  const none = said({ status: "none", versus: { ...versus, breaks: 0 } });
  assert.match(none, /The model reports no change in behaviour\./);
  const unsent = ["resolve (dns_server.py:337)"];
  assert.match(
    said({ status: "unclear", unsent }),
    /Not sent, for lack of room: other code that uses what you edited \( ?1\) resolve/,
  );
});

test("a server that cannot start is said to be one", () => {
  const said = show(
    analysis({
      unloaded: [
        {
          path: "server.py",
          loads: "words.py",
          line: 2,
          text: "from words import far",
          why: "imports what is gone from words.py",
          steps: 1,
          role: "code",
          late: false,
        },
      ],
      workflows: [
        {
          entry: { id: "x", name: "GET /health", path: "server.py", line: 9 },
          label: "API",
          estimate: 100,
          broken: true,
          changed: false,
          unloaded: "server.py",
          trace: [],
        },
      ],
    }),
  );
  assert.match(said, /Cannot load any more \(1\)/);
  assert.match(said, /imports what is gone from words\.py/);
  assert.match(said, /GET \/health does not start, as server\.py cannot load/);
});

test("the comparison says what is about this edit, and what is not", () => {
  const question = {
    asks: "Which uses do not fit any more?",
    model: { says: "It names checkout." },
    rules: { says: "7 uses in checkout, invoices and 5 more." },
    verdict: "part",
    why: "The model names 1 of the 7 places.",
  };
  const scores = [
    { asks: "Sees that something changes", model: 1, model_of: 1 },
  ];
  const track = {
    measured_on: "2026-12-28",
    model: "m",
    answered_by: "m",
    groups: [
      {
        project: "lending",
        files: 9,
        edits: 34,
        answers: 102,
        asked_on: "2026-12-28",
        scores,
      },
      {
        project: "networkx",
        large: true,
        files: 583,
        edits: 12,
        answers: 0,
        scores: [
          { ...scores[0], model: 0, model_of: 0, rules: 8, rules_of: 8 },
        ],
      },
    ],
  };
  const props = { stale: false, go() {} };
  const of = { questions: [question], both: 3, agree: 1, part: 2, track };
  const { html, text } = render(Compared, { ...props, of });
  assert.match(
    text,
    /agree on 1 of the 3 questions that both answer, and in part on 2/,
  );
  assert.match(text, /The AI names fewer/);
  assert.match(text, /in our own test\. These figures are not about your edit/);
  // Large projects first, and what was not measured is said and not left out.
  assert.match(text, /Large real projects, 12 edits.*Small projects, 34 edits/);
  assert.match(text, /changes Not asked yet 100% 8 of 8/);
  assert.match(text, /583 files\)\. The AI has no score for these edits yet/);
  assert.match(
    text,
    /asked 102 times, last on 2026-12-28\. The question was improved since/,
  );
  assert.doesNotMatch(html, /<details open/);
  const none = { ...of, both: 0, agree: 0, part: 0 };
  const said = render(Compared, { ...props, of: none }).text;
  assert.match(said, /The AI had no answer, so only the static analysis/);
  assert.doesNotMatch(said, /both say the same/);
});

test("a test that must fail is told from one that may pass", () => {
  const place = (name) => ({ id: name, name, path: name + ".py", line: 3 });
  const said = show(
    analysis({
      breaks: [],
      tests: [
        {
          place: place("test_a"),
          trace: [],
          fails: "test_a.py cannot load: it needs b.py",
        },
        { place: place("test_b"), trace: [] },
      ],
      reach: { ...analysis().reach, downstream: 62, files: 63, certain: 7 },
    }),
  );
  assert.match(
    said,
    /test_a Fails for certain test_a\.py cannot load: it needs b\.py\./,
  );
  assert.match(
    said,
    /others have a way to the edited code, and may pass all the same/,
  );
  assert.match(said, /7 for certain, 55 possibly/);
  const guess = "No way from this test to the edited code was found";
  const only = show(
    analysis({ tests: [{ place: place("test_c"), trace: [], guess }] }),
  );
  assert.match(only, /test_c A guess No way from this test/);
  assert.doesNotMatch(only, /Fails for certain/);
});

test("the map under the editor can be made smaller, by hand and by keyboard", () => {
  const { html, text } = render(LowerPanel, {
    title: "How the effect spreads",
    children: "the map",
  });
  assert.match(html, /role="separator" tabindex="0"/i);
  assert.match(html, /aria-orientation="horizontal"/);
  // More than half of the height is for the code until the reader decides otherwise.
  assert.match(html, /aria-valuenow="36"/);
  assert.match(html, /--lower:36%/);
  assert.match(html, /<button aria-expanded="true">Hide<\/button>/);
  assert.match(text, /the map/);
});
