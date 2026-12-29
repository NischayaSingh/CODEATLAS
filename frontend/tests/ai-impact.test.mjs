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
const { EXAMPLES } = load("../src/views/impact/demo.ts");
const { Newest } = load("../src/lib/newest.ts");
const shop = (path) => read("../../backend/codeatlas/samples/shop/" + path);

test("the guided examples fit the sample that comes with CodeAtlas", () => {
  for (const { files, steps } of EXAMPLES) {
    const texts = Object.fromEntries(files.map((p) => [p, shop(p)]));
    for (const step of steps)
      for (const [path, from, to] of step.edits) {
        assert.ok(texts[path], path + " is one of the files of the example");
        // Found once, so that the edit lands where it is meant to.
        assert.equal(texts[path].split(from).length, 2, from);
        assert.ok(!texts[path].includes(to), "not done yet: " + to);
        texts[path] = texts[path].replace(from, () => to);
      }
    // Each step stays recognisable after the later ones.
    for (const step of steps)
      for (const [path, , to] of step.edits)
        assert.ok(texts[path].includes(to));
  }
});

test("the first example makes the edits whose test run is checked", () => {
  const patches = ["1-rule", "2-caller"].map((name) =>
    read("../../scripts/repair_demo/" + name + ".patch"),
  );
  assert.equal(EXAMPLES[0].steps.length, patches.length);
  EXAMPLES[0].steps.forEach(({ edits }, n) => {
    const lines = patches[n].split("\n");
    const [path] = edits[0];
    assert.ok(lines.includes("+++ b/" + path));
    const was = shop(path);
    let now = was;
    for (const [, from, to] of edits) now = now.replace(from, () => to);
    const [old, fresh] = [was.split("\n"), now.split("\n")];
    const marked = (sign) =>
      lines
        .filter((l) => l[0] === sign && !l.startsWith(sign.repeat(3)))
        .map((l) => l.slice(1));
    assert.deepEqual(
      marked("-"),
      old.filter((l, i) => l !== fresh[i]),
    );
    assert.deepEqual(
      marked("+"),
      fresh.filter((l, i) => l !== old[i]),
    );
  });
});

test("a slow answer about earlier edits does not replace a newer one", () => {
  const shown = new Newest();
  assert.ok(shown.take(3, "first"));
  // Asked at 4 and at 5, and the answer to 5 is there first.
  assert.ok(shown.take(5, "newer"));
  assert.ok(!shown.take(4, "late"));
  assert.equal(shown.value, "newer");
  // The same edits can be checked again.
  assert.ok(shown.take(5, "again"));
  // Everything was reset: an answer that is still on its way comes too late.
  assert.ok(shown.take(6, undefined));
  assert.ok(!shown.take(5, "late"));
  assert.equal(shown.value, undefined);
});

test("each use case on the home page opens something that exists", () => {
  const { SITUATIONS, nodeAt } = load("../src/lib/place.ts");
  const views = read("../src/main.tsx");
  const samples = read("../../backend/codeatlas/indexing/samples.py");
  assert.equal(SITUATIONS.length, 4);
  for (const { sample, place } of SITUATIONS) {
    assert.ok(samples.includes(`"${sample}"`), sample);
    assert.ok(views.includes(`"${place.view}"`), place.view);
    if (place.example)
      assert.ok(
        EXAMPLES.some((x) => x.name === place.example),
        place.example,
      );
  }
  // A copy of a project has other paths, so the full name finds the code too.
  const node = { id: "paragraph:cbl:app/A.cbl#A.PAY", qualname: "A.PAY" };
  assert.equal(nodeAt({ nodes: [node] }, "A.PAY"), node);
  assert.equal(nodeAt({ nodes: [node] }, node.id), node);
  assert.equal(nodeAt({ nodes: [node] }, ""), undefined);
  assert.equal(nodeAt(undefined, "A.PAY"), undefined);
});
