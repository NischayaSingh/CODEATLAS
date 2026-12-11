import React, { useState, useEffect } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  type Node as Box,
  type Edge as Link,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import Sequence from "./Sequence";
import ELK from "elkjs/lib/elk.bundled.js";
import { api } from "./client";
const elk = new ELK();
export default function Diagram({
  repo,
  id,
  view,
  onSelect,
  onLine,
}: {
  repo: string;
  id: string;
  view: string;
  onSelect: (id: string) => void;
  onLine: (n: number) => void;
}) {
  const [mode, change] = useState("cfg"),
    [depth, setDepth] = useState(4),
    [dir, setDir] = useState("both"),
    [noise, filter] = useState(false),
    [boxes, nodes] = useState<Box[]>([]),
    [links, edges] = useState<Link[]>([]),
    [status, setStatus] = useState(""),
    [stack, history] = useState<string[]>([]);
  useEffect(() => {
    let live = true;
    nodes([]);
    if (!id) {
      setStatus("Select a symbol to explore.");
      return;
    }
    if (view === "Flow" && mode === "Execution") return;
    setStatus("Building diagram…");
    (async () => {
      const r = await api.GET("/flow/{mode}/{key}", {
        params: {
          path: { mode: view === "Dependencies" ? view : mode, key: id },
          query: { repo, depth, direction: dir, hide_noise: noise },
        },
      });
      if (!r.data) throw Error("Diagram unavailable");
      const d = r.data;
      const es = (d.roads ?? []).map((r, i) => ({
        id: String(i),
        sources: [r.src],
        targets: [r.dst],
      }));
      const layout = await elk.layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": mode === "cfg" && view === "Flow" ? "DOWN" : "RIGHT",
        },
        children: d.stops?.map((n) => ({ id: n.id, width: 210, height: 65 })),
        edges: es,
      });
      if (!live) return;
      nodes(
        (d.stops ?? []).map((s, i) => ({
          id: s.id,
          position: { x: layout.children![i].x!, y: layout.children![i].y! },
          data: {
            label: (
              <>
                <small>
                  {s.kind} · L{s.line}
                </small>
                <br />
                {s.label}
                {s.callees?.map((c) => (
                  <button
                    key={c}
                    onClick={(e) => {
                      e.stopPropagation();
                      history((v) => [...v, id]);
                      onSelect(c);
                    }}
                  >
                    ↳ {c.split("#").pop()?.split(".").pop()}
                  </button>
                ))}
              </>
            ),
            symbol: s.symbol,
            line: s.line,
          },
          style: {
            width: 210,
            background: ["If", "For", "While", "IF", "EVALUATE"].includes(
              s.kind,
            )
              ? "#5b4b30"
              : "#26423c",
            borderRadius: ["endpoint", "Return", "Raise"].includes(s.kind)
              ? "28px"
              : "5px",
            color: "#e2f0e2",
            border: "1px solid #849b82",
          },
        })),
      );
      edges(
        (d.roads ?? []).map((r, i) => ({
          id: String(i),
          source: r.src,
          target: r.dst,
          label: r.label,
          markerEnd: { type: MarkerType.ArrowClosed },
        })),
      );
      setStatus(d.stops?.length ? "" : "No statement flow for this selection.");
    })().catch((e) => live && setStatus(String(e)));
    return () => {
      live = false;
    };
  }, [id, repo, view, mode, depth, dir, noise]);
  return (
    <>
      <nav>
        {view === "Flow" ? (
          <select
            aria-label="Flow mode"
            value={mode}
            onChange={(e) => change(e.target.value)}
          >
            <option value="cfg">Street View</option>
            <option value="Execution">Execution path</option>
            <option>Business</option>
          </select>
        ) : (
          <select
            aria-label="Direction"
            value={dir}
            onChange={(e) => setDir(e.target.value)}
          >
            {["both", "up", "down"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
        <label>
          Depth{" "}
          <input
            type="range"
            min="1"
            max="4"
            value={depth}
            onChange={(e) => setDepth(+e.target.value)}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={noise}
            onChange={(e) => filter(e.target.checked)}
          />
          Hide utilities
        </label>
        {stack.length > 0 && (
          <button
            onClick={() => {
              onSelect(stack.at(-1)!);
              history((v) => v.slice(0, -1));
            }}
          >
            Back
          </button>
        )}
      </nav>
      <div className="diagram">
        {mode === "Execution" && view === "Flow" && id ? (
          <Sequence
            repo={repo}
            id={id}
            depth={depth}
            noise={noise}
            onSelect={onSelect}
            onLine={onLine}
          />
        ) : status ? (
          <p>{status}</p>
        ) : (
          <ReactFlow
            key={id + view + mode + depth}
            nodes={boxes}
            edges={links}
            fitView
            colorMode="dark"
            onNodeClick={(_, n) => {
              if (n.data.symbol !== id) onSelect(String(n.data.symbol));
              onLine(Number(n.data.line));
            }}
          >
            <Background />
            <Controls />
          </ReactFlow>
        )}
      </div>
    </>
  );
}
