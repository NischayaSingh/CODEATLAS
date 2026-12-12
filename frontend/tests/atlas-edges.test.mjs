import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import ts from "typescript";
import * as d3 from "d3-hierarchy";

function load(name, dependencies) {
  const source = readFileSync(
    new URL("../src/views/atlas/" + name + ".ts", import.meta.url),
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
const layout = load("atlasLayout", { "d3-hierarchy": d3 });
const { edgeGeometry } = load("atlasEdges", { "./atlasLayout": layout });

test("transactions demo has a border-to-border road for each directed domain pair", (t) => {
  const directory = mkdtempSync(join(tmpdir(), "atlas-edge-test-"));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const root = fileURLToPath(new URL("../../", import.meta.url));
  const demo = JSON.parse(
    execFileSync(
      join(root, ".venv/bin/python"),
      [
        "-c",
        [
          "from pathlib import Path",
          "from codeatlas.indexing.engine import index",
          "from codeatlas.views.atlas import aggregate",
          "g = index(Path('demo/transactions'), persist=False)",
          "print(aggregate(g,0).model_dump_json())",
        ].join("\n"),
      ],
      {
        cwd: root,
        env: {
          ...process.env,
          CODEATLAS_DATA: directory,
          PYTHONPATH: "backend",
        },
      },
    ),
  );
  const nodes = new Map(demo.nodes.map((n) => [n.id, n]));
  const domain = (id) =>
    nodes.get(id)?.domain_id || (nodes.get(id)?.kind === "domain" ? id : null);
  const pairs = new Set(
    demo.edges.flatMap((e) => {
      const src = domain(e.src),
        dst = domain(e.dst);
      return src && dst && src !== dst ? [JSON.stringify([src, dst])] : [];
    }),
  );
  assert.ok(pairs.size > 0);
  const tiles = demo.nodes.map((n) => ({
    ...n,
    weight: 1,
    group: n.domain_id || n.id,
    container: false,
  }));
  const cells = layout.layoutTerritories({ tiles, width: 1600, height: 900 });
  const rectangles = layout.indexRectangles(cells, new Map());
  const roads = edgeGeometry(demo.edges, rectangles, nodes, 0, "", "", 1);
  const onBorder = ([x, y], r) =>
    x >= r.x &&
    x <= r.x + r.w &&
    y >= r.y &&
    y <= r.y + r.h &&
    (x === r.x || x === r.x + r.w || y === r.y || y === r.y + r.h);
  for (const { e, path } of roads) {
    assert.ok(onBorder(path[0], rectangles.get(e.src)));
    assert.ok(onBorder(path.at(-1), rectangles.get(e.dst)));
    pairs.delete(JSON.stringify([e.src, e.dst]));
  }
  assert.deepEqual([...pairs], []);
});

test("collapsed descendants and grouped endpoints reuse the rendered cells", () => {
  const left = {
    id: "territory",
    x: 0,
    y: 0,
    w: 90,
    h: 60,
    more: 0,
    members: [],
  };
  const right = {
    id: "group",
    x: 90,
    y: 0,
    w: 90,
    h: 60,
    more: 2,
    members: ["group", "hidden"],
  };
  const rectangles = layout.indexRectangles([left, right], new Map());
  const nodes = new Map([
    ["child", { id: "child", kind: "function", parent_id: "territory" }],
  ]);
  const edges = ["hidden", "group"].map((dst, i) => ({
    id: "e" + i,
    src: "child",
    dst,
    weight: 2,
    confidence: 1,
  }));
  const [road] = edgeGeometry(edges, rectangles, nodes, 2, "", "", 1);
  assert.deepEqual(
    [road.e.src, road.e.dst, road.e.weight],
    ["territory", "group", 4],
  );
  assert.equal(road.path[0][0], 90);
  assert.equal(road.path.at(-1)[0], 90);
  assert.notDeepEqual(road.path[0], road.path.at(-1));
});
