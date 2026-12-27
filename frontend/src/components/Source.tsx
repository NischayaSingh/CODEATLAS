import React, { useEffect, useRef, useState } from "react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/java/java.contribution";
import "monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import "monaco-editor/esm/vs/basic-languages/solidity/solidity.contribution";
import "monaco-editor/esm/vs/basic-languages/typescript/typescript.contribution";
import "monaco-editor/esm/vs/editor/contrib/codelens/browser/codelensController.js";
import Worker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import { api, type Node, type Atlas } from "../lib/client";
// Languages the editor can color, by the names this app uses for them.
const HIGHLIGHTED: Record<string, string> = {
  py: "python",
  java: "java",
  ts: "typescript",
  sol: "sol",
};
self.MonacoEnvironment = { getWorker: () => new Worker() };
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
/** How much of the work area the code may take, in percent. */
const TALLEST = 75;
const editorTheme = () =>
  document.body.classList.contains("light") ? "atlas-light" : "atlas-dark";
export default function Source({
  repo,
  node,
  onLocate,
  line,
  onSave,
  graph,
  onView,
  startClosed = false,
  reads = 0,
  openRequest,
  asked = false,
  note = "",
  covers,
  onCursor,
}: {
  onCursor?: (line: number) => void;
  /** Goes up each time someone asks for code. */
  openRequest: number;
  /** The last request was for this item. */
  asked?: boolean;
  /** Why this code is shown, when it is not the item's own. */
  note?: string;
  /** Which side of the city it hides, in 3D. */
  covers?: "bottom";
  repo: string;
  node: Node;
  onLocate: (n: Node) => void;
  line?: number;
  onSave: () => void;
  graph: Atlas;
  onView: (v: string, n: Node) => void;
  /** Keep the code out of the way until it is asked for. */
  startClosed?: boolean;
  /** Goes up when the files on disk were read again. */
  reads?: number;
}) {
  const [height, setHeight] = useState(30);
  const clamp = (n: number) => Math.max(12, Math.min(TALLEST, n));
  const host = useRef<HTMLDivElement>(null),
    editor = useRef<monaco.editor.IStandaloneCodeEditor>(),
    state = useRef({ repo, node, onLocate, onCursor, locked: false }),
    dec = useRef<monaco.editor.IEditorDecorationsCollection>();
  const [locked, lock] = useState(false),
    [status, setStatus] = useState("");
  const [available, setAvailable] = useState<{
    repo: string;
    path: string;
    empty: boolean;
  }>();
  const drawer = useRef<HTMLDivElement>(null);
  const [closed, setClosed] = useState(startClosed);
  useEffect(
    () => setClosed(startClosed),
    [repo, node.id, openRequest, startClosed],
  );
  const original = useRef("");
  const [editing, edit] = useState(false);
  // Edits not saved yet wait here while another file is on screen.
  const drafts = useRef(new Map<string, { text: string; base: string }>());
  const unsaved = useRef(false);
  unsaved.current = editing;
  useEffect(() => {
    editor.current?.updateOptions({ readOnly: !editing });
  }, [editing]);
  state.current = { repo, node, onLocate, onCursor, locked };
  useEffect(() => {
    const ed = monaco.editor.create(host.current!, {
      automaticLayout: true,
      readOnly: true,
      minimap: { enabled: false },
      theme: editorTheme(),
      language: "python",
      fontSize: 12.5,
      fontFamily:
        "'JetBrainsMonoNL Nerd Font', 'JetBrains Mono', 'SF Mono', Menlo, monospace",
      scrollBeyondLastLine: false,
    });
    editor.current = ed;
    const themes = new MutationObserver(() =>
      monaco.editor.setTheme(editorTheme()),
    );
    themes.observe(document.body, { attributeFilter: ["class"] });
    dec.current = ed.createDecorationsCollection();
    let timer: ReturnType<typeof setTimeout>;
    const sub = ed.onDidChangeCursorPosition((e) => {
      clearTimeout(timer);
      if (e.source !== "mouse" && e.source !== "keyboard") return;
      const ctx = state.current;
      if (ctx.locked) return;
      ctx.onCursor?.(e.position.lineNumber);
      timer = setTimeout(async () => {
        const { data } = await api.GET("/locate", {
          params: {
            query: {
              repo: ctx.repo,
              path: ctx.node.path!,
              line: e.position.lineNumber,
            },
          },
        });
        if (
          data &&
          state.current.repo === ctx.repo &&
          state.current.node.id === ctx.node.id
        )
          ctx.onLocate(data);
      }, 200);
    });
    return () => {
      clearTimeout(timer);
      sub.dispose();
      themes.disconnect();
      ed.getModel()?.dispose();
      ed.dispose();
    };
  }, []);
  const [version, bump] = useState(0);
  useEffect(() => {
    let live = true;
    let loaded = false;
    const key = repo + "\n" + node.path;
    setAvailable(undefined);
    setStatus("Loading source…");
    api
      .GET("/source", { params: { query: { repo, path: node.path! } } })
      .then((r) => {
        if (!live) return;
        if (!r.data) throw Error("Source unavailable");
        const empty = !r.data.text.trim();
        setAvailable({ repo, path: node.path!, empty });
        const draft = drafts.current.get(key);
        // Saving is checked against the text the edits were made in.
        original.current = draft?.base ?? r.data.text;
        drafts.current.delete(key);
        edit(draft !== undefined);
        editor.current?.setValue(draft?.text ?? r.data.text);
        loaded = true;
        bump((i) => i + 1);
        setStatus(
          draft === undefined
            ? empty
              ? "This file is empty."
              : ""
            : draft.base === r.data.text
              ? "Your unsaved edits to this file are still here."
              : "This file changed on disk after you began editing. Copy your edits, then reload the page.",
        );
      })
      .catch(() => {
        if (!live) return;
        editor.current?.setValue("");
        setAvailable({ repo, path: node.path!, empty: true });
        setStatus("The code could not be loaded. Check the connection.");
      });
    return () => {
      live = false;
      const text = editor.current?.getValue();
      if (loaded && unsaved.current && text && text !== original.current)
        drafts.current.set(key, { text, base: original.current });
    };
  }, [repo, node.path, reads]);
  useEffect(() => {
    const start = line ?? node.start_line ?? 1,
      end = line ?? node.end_line ?? start;
    editor.current?.revealLineInCenter(start);
    dec.current?.set([
      {
        range: new monaco.Range(start, 1, end, 1),
        options: {
          isWholeLine: true,
          className: "selectedLines",
          linesDecorationsClassName: "selectedGutter",
        },
      },
    ]);
  }, [node.id, line, version]);
  const ready = available?.repo === repo && available.path === node.path;
  const visible = ready && !closed && (asked || !available.empty);
  // A request is answered even when the code was already on screen: it gets more
  // room, moves into view and is marked for a moment.
  const answered = useRef(0);
  useEffect(() => {
    if (!asked || !visible || answered.current === openRequest) return;
    answered.current = openRequest;
    setHeight((h) => Math.max(h, 55));
    const el = drawer.current;
    el?.scrollIntoView({ block: "nearest" });
    el?.classList.remove("answered");
    void el?.offsetWidth;
    el?.classList.add("answered");
    const timer = setTimeout(() => {
      editor.current?.revealLineInCenter(line ?? node.start_line ?? 1);
      editor.current?.focus();
    }, 60);
    return () => clearTimeout(timer);
  }, [asked, visible, openRequest]);
  const viewRef = useRef(onView);
  viewRef.current = onView;
  useEffect(() => {
    const ed = editor.current,
      model = ed?.getModel();
    if (!ed || !model || !version) return;
    const language =
      node.lang === "ts" && /\.[cm]?jsx?$/.test(node.path)
        ? "javascript"
        : (HIGHLIGHTED[node.lang] ?? "plaintext");
    monaco.editor.setModelLanguage(model, language);
    const incoming = new Map<string, string[]>();
    for (const edge of graph.edges) {
      if (["CONTAINS", "CO_CHANGES"].includes(edge.kind)) continue;
      const list = incoming.get(edge.dst) ?? [];
      list.push(edge.src);
      incoming.set(edge.dst, list);
    }
    const targets = graph.nodes.filter(
      (n) =>
        n.path === node.path &&
        ["function", "method", "paragraph"].includes(n.kind),
    );
    const commands = targets.map((n) => {
      const upstream = new Set([n.id]);
      for (const id of upstream) {
        for (const other of incoming.get(id) ?? []) upstream.add(other);
      }
      return {
        id: ed.addCommand(0, () => viewRef.current("Impact", n))!,
        tooltip: "Open the change report",
        title:
          "Used by " +
          (n.metrics?.fan_in ?? 0) +
          " · Reaches " +
          (upstream.size - 1) +
          " · complexity " +
          (n.metrics?.complexity ?? 0),
      };
    });
    const provider = monaco.languages.registerCodeLensProvider(language, {
      provideCodeLenses(m) {
        return {
          lenses:
            m === model
              ? targets.map((n, i) => ({
                  range: new monaco.Range(
                    n.start_line ?? 1,
                    1,
                    n.start_line ?? 1,
                    1,
                  ),
                  command: commands[i],
                }))
              : [],
          dispose() {},
        };
      },
    });
    return () => provider.dispose();
  }, [version, graph, node.path]);
  return (
    <>
      {closed && ready && (
        <button className="drawer-reopen" onClick={() => setClosed(false)}>
          Open code
        </button>
      )}
      <div
        ref={drawer}
        className="source code-drawer"
        data-covers={covers}
        style={{ height: height + "%" }}
        hidden={!visible}
      >
        <div className="drawer-controls">
          <div
            className="drawer-grip"
            role="separator"
            tabIndex={0}
            aria-label="Resize code drawer"
            aria-orientation="horizontal"
            aria-valuemin={12}
            aria-valuemax={TALLEST}
            aria-valuenow={Math.round(height)}
            onPointerDown={(e) => {
              e.preventDefault();
              e.currentTarget.setPointerCapture(e.pointerId);
            }}
            onPointerMove={(e) => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
              const box = e.currentTarget
                .closest(".work-area")!
                .getBoundingClientRect();
              setHeight(clamp((100 * (box.bottom - e.clientY)) / box.height));
            }}
            onKeyDown={(e) => {
              if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(e.key))
                return;
              e.preventDefault();
              setHeight(
                clamp(
                  e.key === "Home"
                    ? 12
                    : e.key === "End"
                      ? TALLEST
                      : height + (e.key === "ArrowUp" ? 2 : -2),
                ),
              );
            }}
          />
          <code>
            {node.path}　·　L{line ?? node.start_line}
          </code>
          {/* The hosted version keeps a copy to look at, not files to change. */}
          {!import.meta.env.VITE_HOSTED && (
            <button
              aria-label={editing ? "Save and re-index" : "Edit source"}
              title={editing ? "Save and re-index" : "Edit source"}
              onClick={async () => {
                if (!editing) {
                  edit(true);
                  return;
                }
                const text = editor.current?.getValue() ?? "";
                const r = await api.PUT("/source", {
                  body: {
                    repo,
                    path: node.path!,
                    original: original.current,
                    text,
                  },
                });
                if (!r.data) {
                  const { detail } = r.error as { detail?: unknown };
                  setStatus(
                    typeof detail === "string"
                      ? detail
                      : "The file was not saved.",
                  );
                  return;
                }
                setStatus("");
                edit(false);
                original.current = text;
                onSave();
              }}
            >
              {editing ? "✓" : "✎"}
            </button>
          )}
          <button
            aria-label={locked ? "Unlock cursor" : "Lock cursor"}
            title={locked ? "Unlock cursor" : "Lock cursor"}
            onClick={() => lock(!locked)}
          >
            {locked ? "🔒" : "🔓"}
          </button>
          <button
            aria-label="Close code"
            title="Close code"
            onClick={() => setClosed(true)}
          >
            ×
          </button>
        </div>
        {(status || note) && <span role="status">{status || note}</span>}
        <div className="editor" ref={host} />
      </div>
    </>
  );
}
