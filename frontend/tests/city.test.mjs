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
const walks = load("walks.ts", {});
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

test("files that share a name are told apart by their folder", () => {
  assert.deepEqual(
    model.labels([
      "app/signal/tests/test_notify.py",
      "app/slack/tests/test_notify.py",
      "app/urls.py",
      "app/api/views.py",
      "app/front/views.py",
    ]),
    [
      "signal/…/test_notify.py",
      "slack/…/test_notify.py",
      "urls.py",
      "api/views.py",
      "front/views.py",
    ],
  );
});

test("a folder is linked with what is outside of it", () => {
  const city = make();
  const at = (path) => by(city, path);
  const { roles, arcs, from } = model.aroundFolder(city, "app/core");
  assert.deepEqual([...from].sort(), [
    at("app/core/fees.py"),
    at("app/core/rules.py"),
  ]);
  assert.equal(roles.get(at("app/api/views.py")), "in");
  assert.equal(roles.get(at("app/data/store.py")), "out");
  assert.equal(arcs.length, 3);
});

test("people walk from door to door, and never through a house", () => {
  const city = make();
  const paths = new walks.Walks(city);
  const start = by(city, "app/api/views.py");
  const others = city.buildings.map((_, i) => i).filter((i) => i !== start);
  const ways = paths.from(start, others);
  assert.equal(ways.size, others.length);
  const beside = (b, x, z) =>
    Math.max(Math.abs(x - b.x) - b.w / 2, Math.abs(z - b.z) - b.d / 2);
  for (const [end, { points, length }] of ways) {
    const count = points.length / 3;
    assert.ok(length > 0);
    const [first, last] = [0, count - 1].map((n) => [
      points[n * 3],
      points[n * 3 + 2],
    ]);
    assert.ok(Math.abs(beside(city.buildings[start], ...first)) < 0.1);
    assert.ok(Math.abs(beside(city.buildings[end], ...last)) < 0.1);
    for (let n = 0; n < count; n++)
      for (const b of city.buildings)
        assert.ok(
          beside(b, points[n * 3], points[n * 3 + 2]) > -0.6,
          "inside " + b.path,
        );
    // Walked back, it is the same way.
    const again = walks.back(walks.back({ points, length }));
    assert.deepEqual([...again.points], [...points]);
  }
});

test("the scene never asks for two pictures at once", () => {
  // Two requests a frame double each time, until the page stands still.
  const asks = [...source.matchAll(/this\.frame = requestAnimationFrame/g)];
  assert.equal(asks.length, 1);
  for (const { index } of asks)
    assert.match(source.slice(Math.max(0, index - 260), index), /!this\.frame/);
});
