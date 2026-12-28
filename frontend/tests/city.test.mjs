import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";
import * as d3 from "d3-hierarchy";
import * as THREE from "three";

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
const air = load("flights.ts", { three: THREE });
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

test("a file has the layer that the architecture diagram gives it", () => {
  const node = (path, layer, kind = "program") => ({
    id: kind + path,
    kind,
    name: path,
    path,
    layer,
    end_line: 10,
  });
  const { lots } = model.survey({
    nodes: [
      node("cbl/SIGNON.cbl", "domain"),
      node("jcl/NIGHTLY.jcl", "domain"),
      node("tests/test_a.py", "test"),
      node("new/file.py", "util"),
    ],
    edges: [],
    tiers: {
      "cbl/SIGNON.cbl": "interface",
      "jcl/NIGHTLY.jcl": "entry",
      "tests/test_a.py": "service",
    },
  });
  assert.deepEqual(Object.fromEntries(lots.map((l) => [l.path, l.layer])), {
    "cbl/SIGNON.cbl": "api",
    "jcl/NIGHTLY.jcl": "entry",
    "tests/test_a.py": "test",
    "new/file.py": "util",
  });
});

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

test("links are sorted by the folder they lead to", () => {
  const city = model.build(
    [
      lot("app/main.py", "api", 90, 5),
      lot("app/money/tax.py", "domain", 90, 5),
      lot("app/money/price.py", "domain", 90, 5),
      lot("app/store/orders.py", "data", 90, 5),
      lot("app/store/carts.py", "data", 90, 5),
      lot("tests/test_main.py", "test", 90, 5),
    ],
    [1, 2, 3, 4]
      .map((to) => ({ from: 0, to, count: to, kind: "call" }))
      .concat({ from: 5, to: 0, count: 3, kind: "call" }),
  );
  const story = model.around(city, 0);
  const found = model.gather(city, story);
  const about = (g) => [g.name, g.role, g.members.length, g.count];
  assert.deepEqual(found.map(about).sort(), [
    ["money", "out", 2, 3],
    ["store", "out", 2, 7],
    ["tests", "in", 1, 3],
  ]);
  // Every link is in one group, whichever way it points.
  const links = found.flatMap((g) => g.links).sort();
  assert.deepEqual(links, [0, 1, 2, 3, 4]);
  // A long list of folders is not opened further than one can read.
  const many = model.build(
    Array.from({ length: 41 }, (_, i) =>
      lot(`p/d${i % 20}/f${i}.py`, "domain", 50, 2),
    ),
    Array.from({ length: 40 }, (_, i) => ({
      from: 0,
      to: i + 1,
      count: 1,
      kind: "call",
    })),
  );
  const few = model.gather(many, model.around(many, 0));
  assert.ok(few.length >= 1 && few.length <= 7);
  assert.equal(few.flatMap((g) => g.links).length, 40);
});

test("of many folders the busiest have a name, and one line stands for the rest", () => {
  const city = model.build(
    Array.from({ length: 13 }, (_, i) =>
      lot(i ? `d${i % 6}/f${i}.py` : "main.py", "domain", 50, 2),
    ),
    Array.from({ length: 12 }, (_, i) => ({
      from: 0,
      to: i + 1,
      count: i + 1,
      kind: "call",
    })),
  );
  const found = model.gather(city, model.around(city, 0));
  assert.deepEqual(
    found.map((g) => [g.name, g.members.length]),
    [
      ["d0", 2],
      ["d5", 2],
      ["d4", 2],
      ["3 other folders", 6],
    ],
  );
  // Nothing is lost, and the strongest link of each comes first.
  assert.equal(new Set(found.flatMap((g) => g.links)).size, 12);
  const { arcs } = model.around(city, 0);
  for (const g of found) {
    const counts = g.links.map((n) => arcs[n].count);
    assert.deepEqual(
      counts,
      [...counts].sort((a, b) => b - a),
    );
  }
});

const fly = (from, to, link = { from: 0, to: 1 }) => ({
  link,
  way: air.rise(from, [from[0], 30, from[2]], [to[0], 30, to[2]], to),
  colour: "#e0ab4f",
  count: 3,
  strong: false,
});
const sky = () => {
  const common = { uPixel: { value: 0.001 }, uHush: { value: 0 } };
  return new air.Flights(common, { value: 0 }, false);
};
const eye = new THREE.Vector3(0, 100, 100);
const run = (all, ms, slow) => {
  for (let t = 0; t < ms; t += 16) all.step(1e9, 16, eye, undefined, slow);
};

test("a plane flies from roof to roof, over what is between", () => {
  const { way } = fly([0, 5, 0], [60, 12, 30]);
  const close = (a, b) => a.every((v, i) => Math.abs(v - b[i]) < 1e-6);
  assert.ok(close(air.over(way, 0), [0, 5, 0]));
  assert.ok(close(air.over(way, 1), [60, 12, 30]));
  assert.ok(air.over(way, 0.5)[1] > 20);
});

test("planes wait where they are while the city is paused", () => {
  const all = sky();
  const link = { from: 0, to: 1 };
  all.set([fly([0, 5, 0], [60, 12, 30])]);
  run(all, 100);
  all.still = true;
  run(all, 16);
  const { gone, drawn } = all.find(link);
  run(all, 3000);
  assert.equal(all.find(link).gone, gone);
  // A line that had only begun is there at once.
  assert.equal(drawn, 1);
  all.still = false;
  run(all, 100);
  assert.ok(all.find(link).gone > gone);
});

test("one can board a plane and lands where the call goes", () => {
  const all = sky();
  const link = { from: 0, to: 1 };
  all.set([fly([0, 5, 0], [60, 12, 30])]);
  run(all, 500);
  assert.ok(all.board(link));
  const start = all.ride.t;
  assert.ok(start < 0.2);
  run(all, 1000);
  assert.ok(all.ride.t > start && all.ride.t < 1);
  run(all, 9000);
  assert.equal(all.ride.t, 1);
  assert.ok(all.ride.at.distanceTo(new THREE.Vector3(60, 12, 30)) < 0.01);
  all.land();
  assert.equal(all.ride, undefined);
});

test("a plane can be caught, and a hint cannot", () => {
  const all = sky();
  const routes = [
    fly([0, 0, 0], [60, 0, 0]),
    fly([0, 0, 50], [60, 0, 50], { from: 2, to: 3 }),
  ];
  const page = (x, y, z) => ({ x: x * 10, y: (z - y) * 10 });
  all.set(routes);
  run(all, 600);
  const { at, id } = all.spots.find((s) => s.line.key === "2>3");
  const q = page(at.x, at.y, at.z);
  const found = all.near(page, q.x + 4, q.y);
  assert.deepEqual([found.link, found.plane], [{ from: 2, to: 3 }, id]);
  // The one that is pointed at slows down, the others fly on.
  const before = all.lines.map((l) => l.gone);
  run(all, 300, { from: 2, to: 3 });
  const [free, held] = all.lines.map((l, i) => l.gone - before[i]);
  assert.ok(held > 0 && held < free / 3);
  all.set(routes, "hint");
  run(all, 100);
  assert.equal(all.near(page, q.x, q.y), undefined);
});
