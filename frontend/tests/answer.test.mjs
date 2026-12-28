import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/answer.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const exports = {};
new Function("exports", outputText)(exports);
const read = (text) => exports.blocks(text.split("\n"));

test("code between backticks is one block, and the backticks are not shown", () => {
  assert.deepEqual(read("The total:\n\n```python\ndef f():\n    a = 1\n\n    return a\n```\nDone."), [
    { line: "The total:" },
    { code: "def f():\n    a = 1\n\n    return a" },
    { line: "Done." },
  ]);
});

test("code in a list, on one line, empty or cut off leaves no stray box", () => {
  assert.deepEqual(read("1. First\n   ```\n   x = 1\n     y\n   ```\n2. Next"), [
    { line: "1. First" },
    { code: "x = 1\n  y" },
    { line: "2. Next" },
  ]);
  assert.deepEqual(read("```x = 1```"), [{ code: "x = 1" }]);
  assert.deepEqual(read("```\n```\nText"), [{ line: "Text" }]);
  assert.deepEqual(read("See\n```js\nlet a"), [{ line: "See" }, { code: "let a" }]);
  assert.deepEqual(read("Uses `total` here"), [{ line: "Uses `total` here" }]);
});
