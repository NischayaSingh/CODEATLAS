// The code editor, set up once for every place that shows code.
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/java/java.contribution";
import "monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import "monaco-editor/esm/vs/basic-languages/solidity/solidity.contribution";
import "monaco-editor/esm/vs/basic-languages/typescript/typescript.contribution";
import "monaco-editor/esm/vs/editor/contrib/codelens/browser/codelensController.js";
import "monaco-editor/esm/vs/editor/contrib/comment/browser/comment.js";
import "monaco-editor/esm/vs/editor/contrib/find/browser/findController.js";
import Worker from "monaco-editor/esm/vs/editor/editor.worker?worker";

self.MonacoEnvironment = { getWorker: () => new Worker() };

/** The editor's name for the language of a file, by its ending. */
export function languageOf(path: string) {
  const end = path.split(".").pop()!.toLowerCase();
  if (end === "py") return "python";
  if (end === "java") return "java";
  if (end === "sol") return "sol";
  if (/^[cm]?tsx?$/.test(end)) return "typescript";
  if (/^[cm]?jsx?$/.test(end)) return "javascript";
  return "plaintext";
}

// The editor shares the app's paper and ink, so the code drawer looks built in.
for (const [name, base, ink] of [
  [
    "atlas-dark",
    "vs-dark",
    ["181d24", "252c35", "8fadc9", "9cb489", "cf8a6a", "8a8577", "cfa95a"],
  ],
  [
    "atlas-light",
    "vs",
    ["fffdf8", "f3eee2", "1f3a5f", "2f5d50", "8c2f39", "8b846f", "8a6420"],
  ],
] as const) {
  const [paper, line, keyword, string, number, comment, type] = ink;
  monaco.editor.defineTheme(name, {
    base,
    inherit: true,
    rules: [
      { token: "keyword", foreground: keyword },
      { token: "string", foreground: string },
      { token: "number", foreground: number },
      { token: "comment", foreground: comment },
      { token: "type", foreground: type },
    ],
    colors: {
      "editor.background": "#" + paper,
      "editor.lineHighlightBackground": "#" + line,
      "editorGutter.background": "#" + paper,
    },
  });
}

export const editorTheme = () =>
  document.body.classList.contains("light") ? "atlas-light" : "atlas-dark";
export const editorFont = {
  fontSize: 12.5,
  fontFamily:
    "'JetBrainsMonoNL Nerd Font', 'JetBrains Mono', 'SF Mono', Menlo, monospace",
};
/** Keeps an editor in the theme of the page. Returns how to stop. */
export function followTheme() {
  const themes = new MutationObserver(() =>
    monaco.editor.setTheme(editorTheme()),
  );
  themes.observe(document.body, { attributeFilter: ["class"] });
  return () => themes.disconnect();
}
export { monaco };
