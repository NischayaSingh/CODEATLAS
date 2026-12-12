import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(
  new URL("../src/views/map3d/map3dModel.ts", import.meta.url),
  "utf8",
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
});
const exports = {};
new Function("require", "exports", outputText)(() => ({}), exports);
const { placeLabels, layout, limit, neighbourhood, reach, fromGraph } = exports;

const overlap = (a, b) =>
  a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

const scene = (count) => ({
  items: Array.from({ length: count }, (_, i) => ({
    id: "n" + i,
    name: "n" + i,
    tier: ["entry", "service", "data"][i % 3],
    paths: [],
  })),
  links: Array.from({ length: count - 1 }, (_, i) => ({
    src: "n" + i,
    dst: "n" + (i + 1),
    kind: "call",
    count: 1,
  })),
});

test("every name is placed and no two names overlap, however crowded", () => {
  const anchors = Array.from({ length: 250 }, (_, i) => ({
    id: String(i),
    x: 200 + (i % 10) * 12,
    y: 200 + Math.floor(i / 10) * 6,
    r: 5,
    w: 80,
    h: 15,
  }));
  const boxes = placeLabels(anchors, new Map(), [], {
    x: 0,
    y: 0,
    w: 600,
    h: 500,
  });
  const all = [...boxes.values()];
  assert.equal(all.length, anchors.length);
  for (let i = 0; i < all.length; i++)
    for (let j = i + 1; j < all.length; j++)
      assert.ok(!overlap(all[i], all[j]), `labels ${i} and ${j} overlap`);
});

test("nodes get their own place and floors follow the tiers", () => {
  for (const count of [5, 40, 240]) {
    const { position, planes } = layout(scene(count), 900, 600);
    assert.equal(position.size, count);
    assert.equal(
      new Set([...position.values()].map((p) => p.join())).size,
      count,
    );
    assert.deepEqual(
      planes.map((p) => p.tier),
      ["entry", "service", "data"],
    );
    assert.ok(planes[0].y > planes[1].y && planes[1].y > planes[2].y);
  }
});

test("focus, size limit and tracing follow the links", () => {
  const s = scene(12);
  assert.deepEqual(
    neighbourhood(s, "n5").items.map((i) => i.id),
    ["n4", "n5", "n6"],
  );
  const small = limit(s, 4, "n0");
  assert.equal(small.items.length, 4);
  assert.ok(small.items.some((i) => i.id === "n0"));
  assert.deepEqual([...reach(s.links, "n9", true)], ["n10", "n11"]);
  assert.equal(reach(s.links, "n9", false).size, 9);
});

test("files and symbols come from the graph with their links added up", () => {
  const node = (id, kind, path, extra = {}) => ({
    id,
    kind,
    path,
    name: id,
    qualname: id,
    layer: "service",
    metrics: {},
    ...extra,
  });
  const graph = {
    nodes: [
      node("a", "module", "a.py"),
      node("f", "function", "a.py"),
      node("g", "function", "b.py"),
      node("t", "table", ""),
      node("unused", "table", ""),
      node("lib", "external_api", "", { is_external: true }),
    ],
    edges: [
      { src: "a", dst: "f", kind: "CONTAINS" },
      { src: "f", dst: "g", kind: "CALLS", weight: 2 },
      { src: "g", dst: "t", kind: "WRITES", weight: 1 },
      { src: "f", dst: "lib", kind: "CALLS", weight: 1 },
    ],
  };
  const files = fromGraph(graph, "files", new Map(), false);
  assert.deepEqual(files.items.map((i) => i.id).sort(), [
    "file:a.py",
    "file:b.py",
    "t",
  ]);
  assert.equal(files.links.find((l) => l.src === "file:a.py").count, 2);
  const symbols = fromGraph(graph, "symbols", new Map(), false);
  assert.deepEqual(symbols.items.map((i) => i.id).sort(), ["f", "g", "t"]);
  assert.equal(symbols.links.find((l) => l.dst === "t").kind, "data");
});
