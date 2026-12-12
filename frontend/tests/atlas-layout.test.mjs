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
