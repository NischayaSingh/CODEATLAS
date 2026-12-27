import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";
import * as d3 from "d3-hierarchy";

function load(name, dependencies) {
  const source = readFileSync(
    new URL("../src/city/" + name, import.meta.url),
    "utf8",
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const exports = {};
  new Function("require", "exports", outputText)(
    (key) => dependencies[key],
    exports,
  );
  return exports;
}
const model = load("model.ts", { "d3-hierarchy": d3 });
const source = readFileSync(
  new URL("../src/city/scene.ts", import.meta.url),
  "utf8",
);

const floors = (n) =>
  Array.from({ length: n }, (_, i) => ({ id: "f" + i, name: "f" + i }));
const lot = (path, layer, lines, tall) => ({
  key: path,
  path,
  id: path,
  layer,
  lines,
  floors: floors(tall),
  entries: 0,
});
const lots = [
  lot("app/api/views.py", "api", 300, 12),
  lot("app/core/fees.py", "domain", 80, 3),
  lot("app/core/rules.py", "domain", 80, 9),
  lot("app/data/store.py", "data", 200, 5),
  lot("tests/test_fees.py", "test", 120, 8),
];
const road = (from, to) => ({ from, to, count: 1, kind: "call" });
const make = () => model.build(lots, [road(0, 1), road(1, 3), road(4, 1)]);
const by = (city, path) => city.buildings.findIndex((b) => b.path === path);

test("buildings stand inside the city and never on each other", () => {
  const { buildings, width, depth } = make();
  assert.equal(buildings.length, lots.length);
  for (const [i, a] of buildings.entries()) {
    assert.ok(a.w > 0 && a.d > 0 && a.h > 0);
    assert.ok(Math.abs(a.x) + a.w / 2 <= width / 2 + 0.01, a.path);
    assert.ok(Math.abs(a.z) + a.d / 2 <= depth / 2 + 0.01, a.path);
    for (const b of buildings.slice(i + 1))
      assert.ok(
        Math.abs(a.x - b.x) >= (a.w + b.w) / 2 - 0.01 ||
          Math.abs(a.z - b.z) >= (a.d + b.d) / 2 - 0.01,
        a.path + " stands on " + b.path,
      );
  }
});

test("more functions make a taller building", () => {
  const city = make();
  const tall = (path) => city.buildings[by(city, path)].h;
  assert.ok(tall("app/core/rules.py") > tall("app/core/fees.py"));
});

test("a report marks the change, what it breaks and the tests to run", () => {
  const city = make();
  const at = (path) => by(city, path);
  for (const b of city.buildings)
    city.where.set(b.path, { building: at(b.path), floor: -1 });
  const { roles, arcs } = model.impact(city, {
    changed: ["app/core/fees.py"],
    // The test leads to the change as well, but is not something it breaks.
    affected: ["app/api/views.py", "tests/test_fees.py"],
    tests: ["tests/test_fees.py"],
    trails: [["app/api/views.py", "app/core/fees.py"]],
  });
  assert.equal(roles.get(at("app/core/fees.py")), "changed");
  assert.equal(roles.get(at("app/api/views.py")), "hit");
  assert.equal(roles.get(at("tests/test_fees.py")), "test");
  assert.equal(roles.has(at("app/data/store.py")), false);
  assert.ok(arcs.length);
});

test("the scene never asks for two pictures at once", () => {
  // Two requests a frame double each time, until the page stands still.
  const asks = [...source.matchAll(/this\.frame = requestAnimationFrame/g)];
  assert.equal(asks.length, 2);
  for (const { index } of asks)
    assert.match(source.slice(Math.max(0, index - 260), index), /!this\.frame/);
});
