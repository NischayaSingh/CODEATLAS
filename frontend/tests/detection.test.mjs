import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
function load(path) {
  const { outputText } = ts.transpileModule(read(path), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const found = {};
  new Function("exports", outputText)(found);
  return found;
}
const { standing } = load("../src/lib/detection.ts");
const { Newest } = load("../src/lib/newest.ts");
const { EXAMPLES } = load("../src/views/impact/demo.ts");
const ready = { model: "groq/some-model", edited: 1, agreed: true, tick: 4 };

test("without a model it says so, and points to the static preview", () => {
  const now = standing({ ...ready, model: "" });
  assert.ok(!now.can);
  assert.match(now.says, /not available.*no AI model.*static preview/);
  // Not before the server has said that there is none.
  assert.equal(standing({ ...ready, model: undefined }).says, "");
});

test("nothing can be asked without consent or edits", () => {
  assert.ok(standing(ready).can);
  assert.ok(!standing({ ...ready, agreed: false }).can);
  assert.match(standing({ ...ready, agreed: false }).says, /Nothing has been/);
  assert.ok(!standing({ ...ready, edited: 0 }).can);
});

test("a question that is on its way names its revision", () => {
  const now = standing({ ...ready, asking: 4 });
  assert.deepEqual([now.can, now.tone], [false, "busy"]);
  assert.match(now.says, /revision 4/);
  // The draft went on, so the question can be put again.
  const late = standing({ ...ready, asking: 3 });
  assert.deepEqual([late.can, late.tone], [true, "stale"]);
});

test("a failure is no answer about the edit", () => {
  const failed = "The AI model did not answer within 30 seconds.";
  const now = standing({ ...ready, failed, answered: 2 });
  assert.ok(now.can && now.says.includes(failed));
  assert.match(now.says, /says nothing about your edit/);
  // With nothing left to ask, an old failure is of no interest.
  assert.match(standing({ ...ready, edited: 0, failed }).says, /^Edit something/);
});

test("an answer about another draft is out of date", () => {
  assert.equal(standing({ ...ready, answered: 4 }).tone, "");
  const old = standing({ ...ready, answered: 3 });
  assert.equal(old.tone, "stale");
  assert.match(old.says, /revision 3, and you are at 4/);
  const reset = standing({ ...ready, edited: 0, answered: 3 });
  assert.match(reset.says, /original again.*about revision 3/);
});

test("a late answer about an earlier draft does not replace a newer one", () => {
  const shown = new Newest();
  assert.ok(shown.take(5, "about 5"));
  assert.ok(!shown.take(4, "about 4, but slower"));
  assert.equal(shown.value, "about 5");
});

test("the example for the model makes the edit and keeps the answer to itself", () => {
  const { about, files, steps } = EXAMPLES.at(-1);
  const patch = read("../../scripts/boundary_demo/edit.patch").split("\n");
  const [[path, from, to]] = steps[0].edits;
  assert.deepEqual([path], files);
  assert.ok(patch.includes("-    " + from) && patch.includes("+    " + to));
  const told = [about, steps[0].title, steps[0].told].join(" ");
  assert.doesNotMatch(told, /equal|exact|5,?000|refuse|reject|accept|boundar/i);
});
