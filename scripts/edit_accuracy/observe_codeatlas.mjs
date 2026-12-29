// What some TypeScript of CodeAtlas answers to many inputs, as JSON.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const [src, typescript] = process.argv.slice(2);
const ts = (await import(pathToFileURL(typescript).href)).default;
const node = createRequire(import.meta.url);

function load(path) {
  const { outputText } = ts.transpileModule(
    readFileSync(src + "/" + path, "utf8"),
    { compilerOptions: { module: "commonjs", target: "es2022" } },
  );
  const found = {};
  const need = (name) => (name === "react" ? {} : node(name));
  new Function("exports", "require", outputText)(found, need);
  return found;
}
const outcome = (call) => {
  try {
    return JSON.stringify(call()) ?? "undefined";
  } catch (e) {
    return e.name + ": " + e.message;
  }
};
const over = (call, given) =>
  Object.fromEntries(given.map((g) => [JSON.stringify(g), outcome(() => call(...g))]));

const { writeLink } = load("lib/link.ts");
const { fileName } = load("lib/names.ts");
const { blocks } = load("lib/answer.ts");
const { partly, standing } = load("lib/detection.ts");
const { mapNames } = load("views/atlas/names.ts");
const FENCE = "```";
const now = { model: "m", edited: 2, agreed: true, tick: 3 };
console.log(
  JSON.stringify({
    writeLink: over(writeLink, [
      [{ repo: "", view: "", at: "" }],
      [{ repo: "", view: "Atlas", at: "x" }],
      [{ repo: "a1", view: "Atlas", at: "" }],
      [{ repo: "a1", view: "Atlas", at: "function:py:a.py#f" }],
    ]),
    fileName: over(fileName, [
      [""],
      ["index.ts"],
      ["main.py"],
      ["views/index.ts"],
      ["app/views/cart.ts"],
      ["cart.ts"],
      ["/index.ts"],
    ]),
    blocks: over(blocks, [
      [[]],
      [["Hello"]],
      [["Look:", FENCE, "  a()", "    b()", FENCE, "Done"]],
      [["Empty:", FENCE, FENCE]],
      [["Blank:", FENCE, "   ", FENCE, "Done"]],
      [["Cut off:", FENCE, "a()"]],
      [["Cut off:", FENCE]],
      [[FENCE + "a()" + FENCE]],
    ]),
    partly: over(partly, [
      [0, 0],
      [0, 2],
      [1, 1],
      [1, 2],
      [2, 2],
      [1, 3],
      [3, 2],
    ]),
    standing: over(
      standing,
      [0, 1, 2].map((broken) => [{ ...now, broken }]),
    ),
    mapNames: over((nodes) => [...mapNames(nodes)], [
      [[]],
      [[{ id: "p", kind: "package", name: "app/views/", parent_id: "d" }]],
      [
        [
          { id: "d", kind: "domain", name: "app" },
          { id: "e", kind: "domain", name: "app" },
          { id: "p", kind: "package", name: "app/views", parent_id: "d" },
        ],
      ],
    ]),
  }),
);
