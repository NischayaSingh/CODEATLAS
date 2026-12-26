import type { PeekController } from "../../components/NodePeek";
import React, { useState, useEffect } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  MarkerType,
  type Node as Box,
  type Edge as Link,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./diagram.css";
import Sequence from "./Sequence";
import ELK from "elkjs/lib/elk.bundled.js";
import { api, type Atlas } from "../../lib/client";
import { fileName } from "../../lib/names";
import {
  escapeXml,
  exportDrawing,
  registerDiagram,
  type Drawing,
} from "../../lib/diagramExport";

const elk = new ELK();

type Style = {
  color: string;
  shape: "box" | "pill" | "decision" | "store";
  word: string;
};
const business: Record<string, Style> = {
  start: { color: "#b0852f", shape: "pill", word: "Trigger" },
  call: { color: "#95678a", shape: "box", word: "Step" },
  decision: { color: "#b0852f", shape: "decision", word: "Decision" },
  reject: { color: "#b4474f", shape: "pill", word: "Rejected" },
  data: { color: "#5a8a6c", shape: "store", word: "Data" },
  transform: { color: "#4a8b8a", shape: "box", word: "Transform" },
  loop: { color: "#b0852f", shape: "box", word: "Loop" },
  external: { color: "#b8674f", shape: "box", word: "External system" },
  end: { color: "#b0852f", shape: "pill", word: "Outcome" },
};
const kinds: Record<string, string> = {
  endpoint: "#b0852f",
  cics_txn: "#b0852f",
  jcl_job: "#b0852f",
  function: "#b0852f",
  method: "#b0852f",
  paragraph: "#b0852f",
  program: "#95678a",
  module: "#95678a",
  class: "#95678a",
  copybook: "#8a8577",
  table: "#5a8a6c",
  datafile: "#5a8a6c",
  common_block: "#5a8a6c",
  external_api: "#b8674f",
};
const DECISIONS = [
  "If",
  "For",
  "While",
  "IF",
  "EVALUATE",
  "Switch",
  "Do",
  "Match",
  "PERFORM",
];

function styleOf(kind: string, view: string, mode: string): Style {
  if (view === "Flow" && mode === "Business")
    return business[kind] ?? business.call;
  if (view === "Flow")
    return {
      color: ["Return"].includes(kind)
        ? "#b0852f"
        : ["Raise", "GOBACK"].includes(kind)
          ? "#b4474f"
          : DECISIONS.includes(kind)
            ? "#b0852f"
            : "#8a8577",
      shape: ["Return", "Raise", "GOBACK"].includes(kind)
        ? "pill"
        : DECISIONS.includes(kind)
          ? "decision"
          : "box",
      word: kind,
    };
  return {
    color: kinds[kind] ?? "#8a8577",
    shape: kind === "table" || kind === "datafile" ? "store" : "box",
    word: kind.replaceAll("_", " "),
  };
}

type Placed = {
  id: string;
  x: number;
  y: number;
  label: string;
  style: Style;
  line: number;
};
type Road = { src: string; dst: string; label: string };
const W = 230;
const H = 66;

/** The same picture as on screen, as a self-contained SVG. */
function toSvg(
  placed: Placed[],
  roads: Road[],
  down: boolean,
  name: string,
): Drawing {
  const light = document.body.classList.contains("light");
  const ink = light
    ? { bg: "#f5f1e8", card: "#fffdf8", text: "#1f2a37", line: "#8a8171" }
    : { bg: "#12161c", card: "#1d232b", text: "#ece5d6", line: "#7d786c" };
  const byId = new Map(placed.map((p) => [p.id, p]));
  const minX = Math.min(...placed.map((p) => p.x)) - 40;
  const minY = Math.min(...placed.map((p) => p.y)) - 40;
  const width = Math.max(...placed.map((p) => p.x)) + W + 40 - minX;
  const height = Math.max(...placed.map((p) => p.y)) + H + 40 - minY;
  const paths = roads
    .map((r) => {
      const a = byId.get(r.src);
      const b = byId.get(r.dst);
      if (!a || !b) return "";
      const [x1, y1] = down ? [a.x + W / 2, a.y + H] : [a.x + W, a.y + H / 2];
      const [x2, y2] = down ? [b.x + W / 2, b.y] : [b.x, b.y + H / 2];
      const [c1x, c1y] = down ? [x1, (y1 + y2) / 2] : [(x1 + x2) / 2, y1];
      const [c2x, c2y] = down ? [x2, (y1 + y2) / 2] : [(x1 + x2) / 2, y2];
      const text = r.label
        ? `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 4}" fill="${ink.line}" font-size="10" text-anchor="middle">${escapeXml(r.label)}</text>`
        : "";
      return `<path data-src="${escapeXml(r.src)}" data-dst="${escapeXml(r.dst)}" d="M ${x1} ${y1} C ${c1x} ${c1y}, ${c2x} ${c2y}, ${x2} ${y2}" fill="none" stroke="${ink.line}" stroke-width="1.5" marker-end="url(#a)"/>${text}`;
    })
    .join("");
  const cards = placed
    .map((p) => {
      const radius =
        p.style.shape === "pill" || p.style.shape === "store"
          ? 30
          : p.style.shape === "decision"
            ? 2
            : 9;
      return `<g data-node="${escapeXml(p.id)}"><title>${escapeXml(p.label)}</title><rect x="${p.x}" y="${p.y}" width="${W}" height="${H}" rx="${radius}" fill="${ink.card}" stroke="${p.style.color}" stroke-width="1.6"/><text x="${p.x + 18}" y="${p.y + 24}" fill="${p.style.color}" font-size="10" font-weight="700">${escapeXml(p.style.word.toUpperCase())} · L${p.line}</text><text x="${p.x + 18}" y="${p.y + 46}" fill="${ink.text}" font-size="12">${escapeXml(p.label.length > 32 ? p.label.slice(0, 31) + "…" : p.label)}</text></g>`;
    })
    .join("");
  return {
    name,
    width,
    height,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="${minX} ${minY} ${width} ${height}" font-family="Avenir Next, Segoe UI, system-ui, sans-serif"><rect x="${minX}" y="${minY}" width="${width}" height="${height}" fill="${ink.bg}"/><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="${ink.line}"/></marker></defs>${paths}${cards}</svg>`,
  };
}

const PROCEDURES = ["function", "method", "paragraph", "program", "endpoint"];

function observeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.body, {
    attributes: true,
    attributeFilter: ["class"],
  });
  return () => observer.disconnect();
}

export default function Diagram({
  repo,
  id,
  view,
  onSelect,
  onLine,
  peek,
  cursor,
  graph,
}: {
  peek?: PeekController;
  repo: string;
  id: string;
  view: string;
  onSelect: (id: string) => void;
  onLine: (n: number) => void;
  cursor?: number;
  graph?: Atlas;
}) {
  const light = React.useSyncExternalStore(observeTheme, () =>
    document.body.classList.contains("light"),
  );
  const [mode, change] = useState("Business"),
    [depth, setDepth] = useState(3),
    [dir, setDir] = useState("both"),
    [noise, filter] = useState(true),
    [data, setData] = useState<{
      placed: Placed[];
      roads: Road[];
      symbols: Map<string, { symbol: string; callees: string[] }>;
      key: string;
    }>(),
    [status, setStatus] = useState(""),
    [stack, history] = useState<string[]>([]);
  const sequence = view === "Flow" && mode === "Execution";
  const down = view === "Flow";
  const title = graph?.nodes.find((n) => n.id === id)?.name ?? "diagram";

  useEffect(() => {
    let live = true;
    setData(undefined);
    if (!id || sequence) {
      setStatus("");
      return;
    }
    setStatus("Building diagram…");
    (async () => {
      const r = await api.GET("/flow/{mode}/{key}", {
        params: {
          path: { mode: view === "Dependencies" ? view : mode, key: id },
          query: { repo, depth, direction: dir, hide_noise: noise },
        },
      });
      if (!r.data) throw Error("Diagram unavailable");
      const stops = r.data.stops ?? [];
      const roads = (r.data.roads ?? []).map((e) => ({
        src: e.src,
        dst: e.dst,
        label: e.label ?? "",
      }));
      const shown =
        view === "Dependencies"
          ? roads.map((e) => ({
              ...e,
              label: e.label.toLowerCase().replaceAll("_", " "),
            }))
          : roads;
      const result = await elk.layout({
        id: "root",
        layoutOptions: {
          "elk.algorithm": "layered",
          "elk.direction": down ? "DOWN" : "RIGHT",
          "elk.spacing.nodeNode": "36",
          "elk.layered.spacing.nodeNodeBetweenLayers": down ? "46" : "90",
          "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
        },
        children: stops.map((n) => ({ id: n.id, width: W, height: H })),
        edges: roads.map((e, i) => ({
          id: String(i),
          sources: [e.src],
          targets: [e.dst],
        })),
      });
      if (!live) return;
      setData({
        key: [id, view, mode, depth, dir, noise].join("|"),
        roads: shown,
        symbols: new Map(
          stops.map((s) => [
            s.id,
            { symbol: s.symbol, callees: s.callees ?? [] },
          ]),
        ),
        placed: stops.map((s, i) => ({
          id: s.id,
          x: result.children![i].x!,
          y: result.children![i].y!,
          label: s.label,
          style: styleOf(s.kind, view, mode),
          line: s.line,
        })),
      });
      setStatus("");
    })().catch((e) => live && setStatus(String(e)));
    return () => {
      live = false;
    };
  }, [id, repo, view, mode, depth, dir, noise]);

  // What to follow instead when the selection is a file, class or table.
  const nearby = React.useMemo(() => {
    if (!graph || !data || data.placed.length) return [];
    const owner = new Map(graph.nodes.map((n) => [n.id, n.parent_id]));
    const inside = (key: string) => {
      let at: string | null | undefined = key;
      while (at && at !== id) at = owner.get(at);
      return at === id;
    };
    const users = new Set(
      graph.edges.filter((e) => e.dst === id).map((e) => e.src),
    );
    return graph.nodes
      .filter(
        (n) =>
          n.id !== id &&
          PROCEDURES.includes(n.kind) &&
          (inside(n.id) || users.has(n.id)),
      )
      .sort(
        (a, b) =>
          Number(a.layer === "test") - Number(b.layer === "test") ||
          (b.metrics?.fan_in ?? 0) - (a.metrics?.fan_in ?? 0) ||
          a.name.localeCompare(b.name),
      )
      .slice(0, 9);
  }, [graph, data, id]);

  // The statement under the editor cursor is outlined in the diagram.
  const marked = React.useMemo(() => {
    if (!data || view !== "Flow") return "";
    if (!cursor) return "";
    const inside = data.placed
      .filter((p) => data.symbols.get(p.id)?.symbol === id && p.line <= cursor)
      .sort((a, b) => b.line - a.line);
    return inside[0]?.id ?? "";
  }, [data, cursor, id, view]);

  const boxes: Box[] = React.useMemo(
    () =>
      (data?.placed ?? []).map((p) => {
        const info = data!.symbols.get(p.id)!;
        const selected =
          view === "Dependencies" ? p.id === id : p.id === marked;
        return {
          id: p.id,
          position: { x: p.x, y: p.y },
          sourcePosition: (down ? "bottom" : "right") as Box["sourcePosition"],
          targetPosition: (down ? "top" : "left") as Box["targetPosition"],
          className: "flow-card " + p.style.shape + (selected ? " marked" : ""),
          data: {
            symbol: info.symbol,
            line: p.line,
            label: (
              <>
                <small style={{ color: p.style.color }}>
                  {p.style.word} · L{p.line}
                </small>
                <span title={p.label}>{p.label}</span>
                {view === "Flow" &&
                  mode === "cfg" &&
                  info.callees.slice(0, 2).map((c) => (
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
          },
          style: { width: W, borderColor: p.style.color },
        };
      }),
    [data, marked, id, view, mode],
  );
  const links: Link[] = React.useMemo(
    () =>
      (data?.roads ?? []).map((r, i) => ({
        id: String(i),
        source: r.src,
        target: r.dst,
        label: r.label,
        type: "default",
        animated:
          view === "Flow" && ["yes", "true", "iterate"].includes(r.label),
        markerEnd: { type: MarkerType.ArrowClosed },
        labelBgStyle: { fill: "var(--bg)" },
        labelStyle: { fill: "var(--muted)", fontSize: 10 },
      })),
    [data, view],
  );

  const drawing = () =>
    data?.placed.length
      ? toSvg(
          data.placed,
          data.roads,
          down,
          `${title} ${view === "Flow" ? mode + " flow" : "dependencies"}`,
        )
      : null;
  useEffect(() => registerDiagram(drawing), [data, title]);

  const starts = React.useMemo(
    () => (graph?.nodes ?? []).filter((n) => n.is_entry_point).slice(0, 24),
    [graph],
  );
  const legend =
    view === "Flow" && mode === "Business"
      ? Object.values(business).filter((s) =>
          data?.placed.some((p) => p.style === s),
        )
      : [];

  return (
    <div className="flow-view">
      <div className="flow-toolbar">
        {view === "Flow" ? (
          <div className="segmented" role="group" aria-label="Flow mode">
            {[
              ["Business", "Business process"],
              ["cfg", "Statements"],
              ["Execution", "Call sequence"],
            ].map(([value, label]) => (
              <button
                key={value}
                aria-pressed={mode === value}
                onClick={() => change(value)}
              >
                {label}
              </button>
            ))}
          </div>
        ) : (
          <div className="segmented" role="group" aria-label="Direction">
            {[
              ["up", "Upstream"],
              ["both", "Both"],
              ["down", "Downstream"],
            ].map(([value, label]) => (
              <button
                key={value}
                aria-pressed={dir === value}
                onClick={() => setDir(value)}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        {(view === "Dependencies" || sequence) && (
          <>
            <label>
              Depth {depth}{" "}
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
              Hide utilities and unknown calls
            </label>
          </>
        )}
        {stack.length > 0 && (
          <button
            onClick={() => {
              onSelect(stack.at(-1)!);
              history((v) => v.slice(0, -1));
            }}
          >
            ← Back
          </button>
        )}
        <span className="arch-spacer" />
        {!sequence && (
          <div className="segmented" role="group" aria-label="Export diagram">
            {(["svg", "png", "html"] as const).map((f) => (
              <button
                key={f}
                disabled={!data?.placed.length}
                onClick={() => {
                  const d = drawing();
                  if (d)
                    void exportDrawing(d, f).catch((e) => setStatus(e.message));
                }}
              >
                {f.toUpperCase()}
              </button>
            ))}
          </div>
        )}
      </div>
      {legend.length > 0 && (
        <p className="flow-legend">
          {legend.map((s) => (
            <span key={s.word}>
              <i style={{ background: s.color }} />
              {s.word}
            </span>
          ))}
        </p>
      )}
      <div className="diagram">
        {!id ? (
          <div className="flow-start">
            <h2>
              {view === "Flow"
                ? "Which process do you want to follow?"
                : "Whose dependencies do you want to see?"}
            </h2>
            <p>
              Pick an entry point here, or select any symbol in the Explorer,
              search or diagram.
            </p>
            <div>
              {starts.map((n) => (
                <button key={n.id} onClick={() => onSelect(n.id)}>
                  <small>{n.kind.replaceAll("_", " ")}</small>
                  {n.name}
                </button>
              ))}
            </div>
          </div>
        ) : sequence ? (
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
        ) : data && !data.placed.length ? (
          <div className="flow-start">
            <h2>{title} has no steps of its own</h2>
            <p>
              {nearby.length
                ? "Follow the code inside it, or the code that uses it."
                : "Choose a function, endpoint or program in the Explorer or search."}
            </p>
            <div>
              {nearby.map((n) => (
                <button key={n.id} onClick={() => onSelect(n.id)}>
                  <small>{fileName(n.path) || n.kind}</small>
                  {n.name}
                </button>
              ))}
            </div>
          </div>
        ) : (
          data && (
            <ReactFlow
              key={data.key}
              nodes={boxes}
              edges={links}
              fitView
              fitViewOptions={{
                padding: 0.12,
                minZoom: view === "Flow" ? 0.6 : 0.3,
                maxZoom: 1.1,
                nodes: view === "Flow" ? boxes.slice(0, 7) : undefined,
              }}
              minZoom={0.1}
              colorMode={light ? "light" : "dark"}
              nodesConnectable={false}
              onNodeMouseEnter={(e, n) =>
                peek?.enter(String(n.data.symbol ?? n.id), e.clientX, e.clientY)
              }
              onNodeMouseLeave={() => peek?.leave()}
              onNodeContextMenu={(e, n) => {
                if (peek) {
                  e.preventDefault();
                  peek.enter(
                    String(n.data.symbol ?? n.id),
                    e.clientX,
                    e.clientY,
                    true,
                  );
                }
              }}
              onNodeClick={(e, n) => {
                peek?.pin(String(n.data.symbol ?? n.id), e.clientX, e.clientY);
                if (view === "Dependencies" && n.data.symbol !== id)
                  onSelect(String(n.data.symbol));
                onLine(Number(n.data.line));
                if (view === "Flow" && n.data.symbol !== id)
                  onSelect(String(n.data.symbol));
              }}
            >
              <Background />
              <Controls showInteractive={false} />
              {boxes.length > 30 && (
                <MiniMap pannable zoomable style={{ width: 120, height: 80 }} />
              )}
            </ReactFlow>
          )
        )}
      </div>
    </div>
  );
}
