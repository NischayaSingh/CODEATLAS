/** Renders the real components to HTML in Node, so that a test can read what a visitor
 *  would. Effects do not run: what is shown is the first picture, from the given props. */
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const node = createRequire(import.meta.url);
const React = node("react");
const { renderToStaticMarkup } = node("react-dom/server");
const SRC = fileURLToPath(new URL("../src/", import.meta.url));

/** Loads modules of src. `stubs` stand in for those that need a browser or a server. */
export function loader(stubs = {}) {
  const loaded = new Map();
  return function load(name) {
    if (name in stubs) return stubs[name];
    const path = ["", ".ts", ".tsx"]
      .map((x) => SRC + name + x)
      .find((p) => /\.tsx?$/.test(p) && existsSync(p));
    if (!path) throw Error("No module " + name);
    if (loaded.has(path)) return loaded.get(path);
    const found = {};
    loaded.set(path, found);
    const { outputText } = ts.transpileModule(readFileSync(path, "utf8"), {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.React,
        esModuleInterop: true,
      },
    });
    const need = (what) => {
      if (what.endsWith(".css")) return {};
      if (!what.startsWith(".")) return node(what);
      return load(resolve(dirname(path), what).slice(SRC.length));
    };
    new Function("exports", "require", outputText)(found, need);
    return found;
  };
}

/** What a component shows, and the same as text without its tags. */
export function render(component, props) {
  const html = renderToStaticMarkup(React.createElement(component, props));
  const text = html
    .replace(/<[^>]+>/g, " ")
    .replaceAll("&quot;", '"')
    .replaceAll("&amp;", "&")
    .replace(/\s+/g, " ")
    .replace(/ ([.,:)])(?= |$)/g, "$1");
  return { html, text };
}
