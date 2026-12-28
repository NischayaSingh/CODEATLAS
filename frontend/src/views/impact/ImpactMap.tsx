import React from "react";
import type { Atlas, Node } from "../../lib/client";
import type { components } from "../../api/schema";
import { exportDrawing, registerDiagram } from "../../lib/diagramExport";

type Impact = components["schemas"]["Impact"];

const BOX = { w: 186, h: 44, gapX: 54, gapY: 12 };
const TOP = 34;
const PER_COLUMN = 10;
const STORES = ["table", "datafile", "common_block"];
const NOT_DEPENDENCIES = ["CONTAINS", "CO_CHANGES", "IMPORTS"];

function observeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.body, { attributeFilter: ["class"] });
  return () => observer.disconnect();
}
const isLight = () => document.body.classList.contains("light");

const clip = (text: string, length = 24) =>
  text.length > length
    ? text.slice(0, length - 10) + "…" + text.slice(-9)
    : text;

type Box = {
  id: string;
  node: Node;
  column: number;
  x: number;
  y: number;
  next: string;
};

/** What the changed code itself relies on, up to three steps away. */
function reliesOn(graph: Atlas, lookup: Map<string, Node>, changed: string[]) {
  const out = new Map<string, string[]>();
  for (const e of graph.edges) {
    if (NOT_DEPENDENCIES.includes(e.kind)) continue;
    out.set(e.src, [...(out.get(e.src) ?? []), e.dst]);
  }
  const found = new Map<string, { distance: number; from: string }>();
  const seen = new Set(changed);
  let edge = changed;
  for (let distance = 1; distance <= 3 && edge.length; distance++) {
    const next: string[] = [];
    for (const from of edge)
      for (const to of out.get(from) ?? []) {
        const node = lookup.get(to);
        if (seen.has(to) || !node) continue;
        // Unknown outside calls would only be noise here.
        if (node.is_external && !STORES.includes(node.kind)) continue;
        seen.add(to);
        found.set(to, { distance, from });
        next.push(to);
      }
    edge = next;
  }
  return found;
}

/** Everything the change reaches: callers on the left, what it uses on the right. */
export default function ImpactMap({
  result,
  name,
  subject,
  graph,
  lookup,
  pick,
  analyse,
  spread,
}: {
  /**
   * Draws how the effect spreads, from the edit on the left outwards, instead of who
   * calls whom. Links in `broken` ("from>to") no longer work; `lit` is one way
   * through that is being looked at.
   */
  spread?: { broken: Set<string>; lit: string[] };
  result: Impact;
  name: string;
  subject: string;
  graph: Atlas;
  lookup: Map<string, Node>;
  pick: (id: string) => void;
  analyse: (id: string) => void;
}) {
  const light = React.useSyncExternalStore(observeTheme, isLight);
  const [problem, setProblem] = React.useState("");
  const [hover, setHover] = React.useState("");
  const [open, setOpen] = React.useState<number[]>([]);
  const [zoom, setZoom] = React.useState(0);
  const [width, setWidth] = React.useState(900);
  const host = React.useRef<HTMLDivElement>(null);
  const drawing = React.useRef<SVGSVGElement>(null);
  React.useEffect(() => setOpen([]), [result]);
  React.useLayoutEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(entry.contentRect.width),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const model = React.useMemo(() => {
    const changed = result.changed.filter((key) => lookup.has(key));
    if (!changed.length) return undefined;
    const hidden = (key: string) => {
      const n = lookup.get(key)!;
      // Tests are listed in the report; here they would hide the real code.
      if (n.layer === "test") return true;
      return ["module", "file"].includes(n.kind) && !n.is_entry_point;
    };
    const affected = result.affected.filter(
      (a) => lookup.has(a.id) && !hidden(a.id),
    );
    const byPath = new Map(result.affected.map((a) => [a.id, a.path]));
    const visible = new Set([...changed, ...affected.map((a) => a.id)]);
    const towards = (path: string[]) =>
      path.slice(1).find((key) => visible.has(key)) ?? changed[0];
    const uses = spread
      ? new Map<string, { distance: number; from: string }>()
      : reliesOn(graph, lookup, changed);
    // Columns: farthest callers on the left, the change, then what it uses.
    const columns = new Map<number, { id: string; next: string }[]>();
    const add = (column: number, key: string, next: string) =>
      columns.set(column, [...(columns.get(column) ?? []), { id: key, next }]);
    for (const key of changed) add(0, key, "");
    // Spreading, each box is one column past the box that it feels the edit through.
    const steps = (key: string): number => {
      const next = towards(byPath.get(key) ?? []);
      return changed.includes(next) ? 1 : Math.min(6, 1 + steps(next));
    };
    for (const a of affected)
      if (!changed.includes(a.id))
        add(
          spread ? steps(a.id) : -Math.min(4, a.distance),
          a.id,
          towards(byPath.get(a.id)!),
        );
    for (const [key, use] of uses)
      if (!visible.has(key) && !hidden(key)) add(use.distance, key, use.from);
    return { columns: [...columns].sort((a, b) => a[0] - b[0]) };
  }, [result, graph, lookup, !spread]);

  const view = React.useMemo(() => {
    if (!model) return undefined;
    const boxes = new Map<string, Box>();
    const heads: { x: number; title: string; side: number }[] = [];
    const extra: { x: number; y: number; column: number; count: number }[] = [];
    const tallest = Math.max(
      ...model.columns.map(([column, items]) =>
        open.includes(column)
          ? items.length
          : Math.min(items.length, PER_COLUMN + 1),
      ),
    );
    const height = TOP + tallest * (BOX.h + BOX.gapY) + 8;
    model.columns.forEach(([column, items], i) => {
      const x = 12 + i * (BOX.w + BOX.gapX);
      const all = open.includes(column) || items.length <= PER_COLUMN + 1;
      const shown = all ? items : items.slice(0, PER_COLUMN);
      const rows = shown.length + (all ? 0 : 1);
      // The edit comes first on the screen when the effect is followed from it.
      const start = spread
        ? TOP
        : TOP + ((tallest - rows) * (BOX.h + BOX.gapY)) / 2;
      shown.forEach((item, row) =>
        boxes.set(item.id, {
          id: item.id,
          node: lookup.get(item.id)!,
          column,
          x,
          y: start + row * (BOX.h + BOX.gapY),
          next: item.next,
        }),
      );
      if (!all)
        extra.push({
          x,
          y: start + shown.length * (BOX.h + BOX.gapY),
          column,
          count: items.length - shown.length,
        });
      const hops = Math.abs(column);
      heads.push({
        x,
        side: Math.sign(column),
        title: !column
          ? spread
            ? "YOUR EDIT"
            : "THE CHANGE"
          : spread
            ? hops === 1
              ? "FEELS IT FIRST"
              : `${hops} STEPS AWAY`
            : column < 0
              ? hops === 1
                ? "BREAKS FIRST"
                : `${hops === 4 ? "4+" : hops} STEPS AWAY`
              : hops === 1
                ? "IT RELIES ON"
                : `${hops} STEPS DOWN`,
      });
    });
    return {
      boxes,
      heads,
      extra,
      height,
      width: 24 + model.columns.length * (BOX.w + BOX.gapX) - BOX.gapX,
    };
  }, [model, open, lookup, !spread]);

  // Hovering a box lights the chain that ties it to the change.
  const chain = React.useMemo(() => {
    const ids = new Set<string>();
    let at = hover;
    // Nothing under the pointer: the way that is being looked at elsewhere.
    if (!at && spread?.lit.some((key) => view?.boxes.has(key)))
      return new Set(spread.lit);
    while (at && !ids.has(at) && view?.boxes.has(at)) {
      ids.add(at);
      at = view.boxes.get(at)!.next;
    }
    return ids;
  }, [hover, view, spread?.lit]);

  const colors = light
    ? { bg: "#f5f1e8", card: "#ffffff", text: "#1f2a37", muted: "#6a6455" }
    : { bg: "#12161c", card: "#1d232b", text: "#ece5d6", muted: "#a69f8f" };
  const tone = (side: number) =>
    side < 0 || (spread && side) ? "#b0852f" : side > 0 ? "#5580a8" : "#b4474f";
  const fails = (from: string, to: string) =>
    !!spread?.broken.has(from + ">" + to);
  const scale =
    zoom || (view ? Math.max(0.6, Math.min(1.15, width / view.width)) : 1);

  const snapshot = React.useCallback(() => {
    const svg = drawing.current;
    if (!svg || !view) return null;
    const copy = svg.cloneNode(true) as SVGSVGElement;
    copy.setAttribute("width", String(view.width));
    copy.setAttribute("height", String(view.height));
    return {
      svg: new XMLSerializer().serializeToString(copy),
      width: view.width,
      height: view.height,
      name: name + " impact",
    };
  }, [view, name]);
  React.useEffect(() => registerDiagram(snapshot), [snapshot]);
  const save = (format: "svg" | "png" | "html") => {
    const made = snapshot();
    if (made)
      void exportDrawing(made, format).catch((e) => setProblem(e.message));
  };

  if (!view) return null;
  return (
    <section
      className="report-map"
      ref={host}
      aria-label={spread ? "How the effect spreads" : "Full impact map"}
    >
      <div className="report-map-head">
        <h2>{spread ? "How the effect spreads" : "Full impact map"}</h2>
        <div className="segmented" role="group" aria-label="Zoom">
          <button
            aria-label="Zoom out"
            onClick={() => setZoom(Math.max(0.35, scale / 1.2))}
          >
            −
          </button>
          <button onClick={() => setZoom(0)}>Fit</button>
          <button
            aria-label="Zoom in"
            onClick={() => setZoom(Math.min(2, scale * 1.2))}
          >
            +
          </button>
        </div>
        <div className="segmented" role="group" aria-label="Export diagram">
          {(["svg", "png", "html"] as const).map((f) => (
            <button key={f} onClick={() => save(f)}>
              {f.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      <p>
        {spread ? (
          <>
            Arrows run from your edit to the code that can feel it, which is the
            opposite of who calls whom. Red no longer works. Click a box to see
            the line.
          </>
        ) : (
          <>
            Code that uses the change is on the left, code that it uses is on
            the right. Click a box to select it, double-click to check it
            instead.
          </>
        )}
      </p>
      {problem && <p role="alert">{problem}</p>}
      <div className="impact-canvas">
        <svg
          key={result.changed.join()}
          ref={drawing}
          xmlns="http://www.w3.org/2000/svg"
          viewBox={`0 0 ${view.width} ${view.height}`}
          width={view.width * scale}
          height={view.height * scale}
          fontFamily="Avenir Next, Segoe UI, system-ui, sans-serif"
          role="group"
          aria-label={`Impact of changing ${subject}`}
        >
          <rect width={view.width} height={view.height} fill={colors.bg} />
          {spread && (
            <defs>
              {["#b0852f", "#b4474f"].map((color) => (
                <marker
                  key={color}
                  id={"spread-" + color.slice(1)}
                  viewBox="0 0 8 8"
                  refX={7}
                  refY={4}
                  markerWidth={7}
                  markerHeight={7}
                  markerUnits="userSpaceOnUse"
                  orient="auto"
                >
                  <path d="M0 0L8 4L0 8Z" fill={color} />
                </marker>
              ))}
            </defs>
          )}
          {view.heads.map((h) => (
            <text
              key={h.x}
              x={h.x + BOX.w / 2}
              y={20}
              textAnchor="middle"
              fontSize={10}
              fontWeight={700}
              letterSpacing={0.8}
              fill={tone(h.side)}
            >
              {h.title}
            </text>
          ))}
          {[...view.boxes.values()].map((b) => {
            const next = view.boxes.get(b.next);
            if (!next) return null;
            // Callers point right at the change; uses point away from it.
            const [from, to] = b.column < 0 ? [b, next] : [next, b];
            const on = chain.has(b.id);
            const x1 = from.x + BOX.w,
              y1 = from.y + BOX.h / 2,
              x2 = to.x,
              y2 = to.y + BOX.h / 2,
              mid = (x1 + x2) / 2;
            const color = fails(from.id, to.id)
              ? tone(0)
              : tone(Math.sign(b.column));
            return (
              <path
                key={b.id}
                data-src={from.id}
                data-dst={to.id}
                className="impact-wave"
                style={{
                  animationDelay: Math.abs(b.column) * 0.16 + "s",
                }}
                d={`M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`}
                fill="none"
                stroke={color}
                markerEnd={
                  spread ? `url(#spread-${color.slice(1)})` : undefined
                }
                strokeWidth={on ? 2.6 : 1.3}
                strokeOpacity={chain.size && !on ? 0.15 : 0.75}
              />
            );
          })}
          {[...view.boxes.values()].map((b) => {
            const side = Math.sign(b.column);
            const entry = b.node.is_entry_point;
            const store = STORES.includes(b.node.kind);
            return (
              <g
                key={b.id}
                data-node={b.id}
                className="impact-box impact-wave"
                style={{
                  animationDelay: Math.abs(b.column) * 0.16 + "s",
                }}
                opacity={chain.size && !chain.has(b.id) ? 0.35 : 1}
                tabIndex={0}
                role="button"
                aria-label={b.node.name + ", " + b.node.kind}
                onMouseEnter={() => setHover(b.id)}
                onMouseLeave={() => setHover("")}
                onClick={() => pick(b.id)}
                onDoubleClick={() => spread || analyse(b.id)}
                onKeyDown={(e) => e.key === "Enter" && pick(b.id)}
              >
                <title>{b.node.qualname || b.node.name}</title>
                <rect
                  x={b.x}
                  y={b.y}
                  width={BOX.w}
                  height={BOX.h}
                  rx={store ? 20 : 3}
                  fill={colors.card}
                  stroke={
                    store
                      ? "#5a8a6c"
                      : tone(fails(b.next, b.id) && spread ? 0 : side)
                  }
                  strokeWidth={!side ? 2.5 : entry ? 2 : 1}
                />
                <text
                  x={b.x + 12}
                  y={b.y + 18}
                  fontSize={12}
                  fontWeight={600}
                  fill={colors.text}
                >
                  {clip(b.node.name)}
                </text>
                <text
                  x={b.x + 12}
                  y={b.y + 33}
                  fontSize={10}
                  fill={colors.muted}
                >
                  {store
                    ? "data store"
                    : clip(
                        (entry ? "entry · " : "") +
                          (b.node.path?.split("/").pop() ?? b.node.kind) +
                          ":" +
                          b.node.start_line,
                        30,
                      )}
                </text>
              </g>
            );
          })}
          {view.extra.map((e) => (
            <g
              key={e.column}
              className="impact-box"
              role="button"
              tabIndex={0}
              onClick={() => setOpen([...open, e.column])}
            >
              <rect
                x={e.x}
                y={e.y}
                width={BOX.w}
                height={BOX.h}
                rx={3}
                fill="none"
                stroke={colors.muted}
                strokeDasharray="4 3"
              />
              <text
                x={e.x + BOX.w / 2}
                y={e.y + 27}
                textAnchor="middle"
                fontSize={12}
                fill={colors.muted}
              >
                + {e.count} more
              </text>
            </g>
          ))}
        </svg>
      </div>
    </section>
  );
}
