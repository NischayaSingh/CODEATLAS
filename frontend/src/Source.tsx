import React, { useEffect, useRef, useState } from "react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import Worker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import { api, type Node } from "./client";
self.MonacoEnvironment = { getWorker: () => new Worker() };
export default function Source({
  repo,
  node,
  onLocate,
  line,
  onSave,
}: {
  repo: string;
  node: Node;
  onLocate: (n: Node) => void;
  line?: number;
  onSave: () => void;
}) {
  const host = useRef<HTMLDivElement>(null),
    editor = useRef<monaco.editor.IStandaloneCodeEditor>(),
    state = useRef({ repo, node, onLocate, locked: false }),
    dec = useRef<monaco.editor.IEditorDecorationsCollection>();
  const [locked, lock] = useState(false),
    [status, setStatus] = useState("");
  const original = useRef("");
  const [editing, edit] = useState(false);
  useEffect(() => {
    editor.current?.updateOptions({ readOnly: !editing });
  }, [editing]);
  state.current = { repo, node, onLocate, locked };
  useEffect(() => {
    const ed = monaco.editor.create(host.current!, {
      automaticLayout: true,
      readOnly: true,
      minimap: { enabled: false },
      theme: "vs-dark",
      language: "python",
      fontSize: 12,
      scrollBeyondLastLine: false,
    });
    editor.current = ed;
    dec.current = ed.createDecorationsCollection();
    let timer: ReturnType<typeof setTimeout>;
    const sub = ed.onDidChangeCursorPosition((e) => {
      clearTimeout(timer);
      if (e.source !== "mouse" && e.source !== "keyboard") return;
      const ctx = state.current;
      if (ctx.locked) return;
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
      ed.getModel()?.dispose();
      ed.dispose();
    };
  }, []);
  const [version, bump] = useState(0);
  useEffect(() => {
    let live = true;
    setStatus("Loading source…");
    api
      .GET("/source", { params: { query: { repo, path: node.path! } } })
      .then((r) => {
        if (!live) return;
        if (!r.data) throw Error("Source unavailable");
        original.current = r.data.text;
        edit(false);
        editor.current?.setValue(r.data.text);
        bump((i) => i + 1);
        setStatus("");
      })
      .catch((e) => live && setStatus(String(e)));
    return () => {
      live = false;
    };
  }, [repo, node.path]);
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
  return (
    <div className="source">
      <div>
        <code>
          {node.path}　·　L{line ?? node.start_line}
        </code>
        <button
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
              setStatus(JSON.stringify(r.error));
              return;
            }
            edit(false);
            original.current = text;
            onSave();
          }}
        >
          {editing ? "Save & re-index" : "Edit source"}
        </button>
        <button onClick={() => lock(!locked)}>
          {locked ? "Unlock cursor" : "Lock cursor"}
        </button>
      </div>
      {status && <span>{status}</span>}
      <div className="editor" ref={host} />
    </div>
  );
}
