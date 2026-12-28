import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";
import * as d3 from "d3-hierarchy";

const source = readFileSync(new URL("../src/views/atlas/atlasLayout.ts",import.meta.url),"utf8");
const {outputText} = ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}});
const exports = {};
new Function("require","exports",outputText)(()=>d3,exports);
test("every node keeps its rectangle across selection and input order changes",()=>{
  const tiles=Array.from({length:32},(_,i)=>({id:String(i),path:"src/"+i,name:"node"+i,group:String(i%3),weight:i+1,container:false}));
  const rects=(state)=>Object.fromEntries(exports.layoutTerritories(state).flatMap(r=>(r.more?r.members:[r.id]).map(id=>[id,[r.x,r.y,r.w,r.h]])));
  for(const width of [360,1600]){
    const state={width,height:640,tiles}, baseline=rects(state);
    assert.equal(Object.keys(baseline).length,tiles.length);
    for(const {id} of tiles)assert.deepEqual(rects({...state,selected:id,tiles:[...tiles].reverse()}),baseline);
  }
});

test("selecting each visible, grouped, or nested node preserves all cached rectangles", () => {
  const tiles = Array.from({length: 15}, (_, i) => ({
    id: String(i), group: "domain", name: String(i), path: String(i), weight: 1, container: false,
  }));
  const layout = exports.layoutTerritories({tiles, width: 320, height: 160});
  assert.ok(layout.some(tile => tile.more));
  const rectangles = exports.indexRectangles(layout, new Map([["alias", "0"]]));
  const parents = new Map([["child", {parent_id: "0"}]]);
  const baseline = structuredClone([...rectangles]);
  for (const id of [...tiles.map(tile => tile.id), "alias", "child"]) {
    const expected = rectangles.get(id === "alias" || id === "child" ? "0" : id);
    assert.ok(expected);
    assert.equal(exports.selectionRectangle(id, rectangles, parents), expected);
    assert.deepEqual([...rectangles], baseline);
  }
});

test("room goes to the most important tiles, and the rest share the last one", () => {
  const tiles = Array.from({length: 40}, (_, i) => ({
    id: String(i), group: i % 2 ? "a" : "b", name: String(i), path: String(i).padStart(2, "0"),
    weight: 1, rank: i, container: false,
  }));
  const layout = exports.layoutTerritories({tiles, width: 480, height: 192});
  const last = layout.filter((r) => r.more);
  assert.equal(last.length, 1);
  assert.equal(last[0].members.length, last[0].more);
  // The highest ranks stand alone, whatever their names are.
  const alone = layout.filter((r) => !r.more).map((r) => Number(r.id));
  assert.ok(Math.min(...alone) > Math.max(...last[0].members.map(Number)));
  // A selection is given the highest rank, and so a tile of its own.
  const chosen = exports.layoutTerritories({
    width: 480, height: 192, tiles: tiles.map((t) => (t.id === "3" ? {...t, rank: Infinity} : t)),
  });
  assert.ok(chosen.some((r) => r.id === "3" && !r.more));
});

test("areas and folders have short names that can be told apart", () => {
  const code = ts.transpileModule(
    readFileSync(new URL("../src/views/atlas/names.ts", import.meta.url), "utf8"),
    {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}},
  ).outputText;
  const found = {};
  new Function("exports", code)(found);
  const names = found.mapNames([
    {id: "d1", kind: "domain", name: "backend"},
    {id: "d2", kind: "domain", name: "backend"},
    {id: "d3", kind: "domain", name: "scripts"},
    {id: "p1", kind: "package", name: "backend/backend/app/analysis", parent_id: "d1", metrics: {sloc: 90}},
    {id: "p2", kind: "package", name: "backend/backend/app/live", parent_id: "d1", metrics: {sloc: 10}},
    {id: "p3", kind: "package", name: "backend/backend/tests", parent_id: "d2", metrics: {sloc: 5}},
  ]);
  assert.equal(names.get("p1"), "analysis");
  assert.equal(names.get("d1"), "backend · analysis");
  assert.equal(names.get("d2"), "backend · tests");
  assert.equal(names.has("d3"), false);
});
