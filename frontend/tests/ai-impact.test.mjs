import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const { outputText } = ts.transpileModule(read("../src/views/impact/demo.ts"), {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
});
const demo = {};
new Function("exports", outputText)(demo);
const shop = (path) => read("../../backend/codeatlas/samples/shop/" + path);

test("the guided example fits the sample that comes with CodeAtlas", () => {
  const texts = Object.fromEntries(demo.DEMO_FILES.map((p) => [p, shop(p)]));
  for (const step of demo.DEMO)
    for (const [path, from, to] of step.edits) {
      assert.ok(texts[path], path + " is one of the files of the example");
      // Found once, so that the edit lands where it is meant to.
      assert.equal(texts[path].split(from).length, 2, from);
      assert.ok(!texts[path].includes(to), "not done yet: " + to);
      texts[path] = texts[path].replace(from, () => to);
    }
  // Each step stays recognisable after the later ones.
  for (const step of demo.DEMO)
    for (const [path, , to] of step.edits) assert.ok(texts[path].includes(to));
});
