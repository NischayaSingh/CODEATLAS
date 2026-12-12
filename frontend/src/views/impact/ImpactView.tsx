import React from "react";
import { api, type Atlas, type Node } from "../../lib/client";
import type { components } from "../../api/schema";
import {
  escapeXml,
  exportDrawing,
  registerDiagram,
} from "../../lib/diagramExport";
import "./impact-view.css";

type Impact = components["schemas"]["Impact"];

const BOX = { w: 186, h: 44, gapX: 54, gapY: 12 };
const TOP = 34;
const PER_COLUMN = 10;
const CALLABLE = ["function", "method", "paragraph", "program", "copybook"];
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
const plural = (n: number, one: string, many = one + "s") =>
  `${n} ${n === 1 ? one : many}`;

type Box = {
  id: string;
  node: Node;
  column: number;
  x: number;
  y: number;
  next: string;
};

/** The most depended-on symbols: good things to try a change on. */
function hotspots(graph: Atlas) {
  return graph.nodes
    .filter(
      (n) =>
        CALLABLE.includes(n.kind) &&
        n.layer !== "test" &&
        !n.is_external &&
        (n.metrics?.fan_in ?? 0) > 0,
    )
    .sort(
      (a, b) =>
        (b.metrics?.fan_in ?? 0) * (1 + (b.metrics?.complexity ?? 0)) -
          (a.metrics?.fan_in ?? 0) * (1 + (a.metrics?.complexity ?? 0)) ||
        a.id.localeCompare(b.id),
    )
    .filter((n, i, all) => all.findIndex((o) => o.name === n.name) === i)
    .slice(0, 5);
}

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

export default function ImpactView({
  repo,
  name,
  revision,
  graph,
  id,
  autoImpact,
  consumeImpact,
  pick,
  highlight,
}: {
  repo: string;
  name: string;
  revision: number;
  graph: Atlas;
  id: string;
  autoImpact: boolean;
  consumeImpact: () => void;
  pick: (id: string) => void;
  highlight: (ids: string[], changed?: string[]) => void;
}) {
  const light = React.useSyncExternalStore(observeTheme, isLight);
  const lookup = React.useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const suggestions = React.useMemo(() => hotspots(graph), [graph]);
  const analysable = (key: string) => {
    const n = lookup.get(key);
    return !!n && !["domain", "package"].includes(n.kind);
  };
  const [target, setTarget] = React.useState(() =>
    analysable(id) ? id : (suggestions[0]?.id ?? ""),
  );
  const [query, setQuery] = React.useState("");
  const [base, setBase] = React.useState("");
  const [head, setHead] = React.useState("");
  const [diff, setDiff] = React.useState("");
  const [source, setSource] = React.useState<"symbol" | "diff">("symbol");
  const [run, setRun] = React.useState(0);
  const [result, setResult] = React.useState<Impact>();
  const [state, setState] = React.useState("");
  const [hover, setHover] = React.useState("");
  const [open, setOpen] = React.useState<number[]>([]);
  const [zoom, setZoom] = React.useState(0);
  const [width, setWidth] = React.useState(900);
  const host = React.useRef<HTMLDivElement>(null);
  const drawing = React.useRef<SVGSVGElement>(null);

  // "What could break?" elsewhere in the app arrives here with a selection.
  React.useEffect(() => {
    if (!autoImpact) return;
    consumeImpact();
    if (analysable(id)) {
      setTarget(id);
      setSource("symbol");
      setRun((v) => v + 1);
    }
  }, [autoImpact]);
  React.useEffect(() => {
    if (!analysable(target)) setTarget(suggestions[0]?.id ?? "");
  }, [graph]);

  React.useEffect(() => {
    let live = true;
    const fromDiff = source === "diff" && !!(diff || base);
    if (!fromDiff && !target) return;
    setState("Working out what this change reaches…");
    api
      .POST("/impact", {
        body: {
          repo,
          ids: fromDiff ? [] : [target],
          diff: fromDiff ? diff : "",
          base: fromDiff && !diff ? base || null : null,
          head: fromDiff && !diff ? head || null : null,
        },
      })
      .then((r) => {
        if (!live) return;
        if (!r.data) throw Error("The change could not be analysed.");
        setResult(r.data);
        setOpen([]);
        setState(
          r.data.changed.length ? "" : "That diff touches no known symbol.",
        );
        highlight(
          [...r.data.changed, ...r.data.affected.map((a) => a.id)],
          r.data.changed,
        );
      })
      .catch((e) => live && setState(e.message));
    return () => {
      live = false;
    };
  }, [repo, target, run, revision]);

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
    if (!result?.changed.length) return undefined;
    const changed = result.changed.filter((key) => lookup.has(key));
    const hidden = (key: string) => {
      const n = lookup.get(key)!;
      return ["module", "file"].includes(n.kind) && !n.is_entry_point;
    };
    const affected = result.affected.filter(
      (a) => lookup.has(a.id) && !hidden(a.id),
    );
    const byPath = new Map(result.affected.map((a) => [a.id, a.path]));
    const visible = new Set([...changed, ...affected.map((a) => a.id)]);
    const towards = (path: string[]) =>
      path.slice(1).find((key) => visible.has(key)) ?? changed[0];
    const uses = reliesOn(graph, lookup, changed);
    // Columns: farthest callers on the left, the change, then what it uses.
    const columns = new Map<number, { id: string; next: string }[]>();
    const add = (column: number, key: string, next: string) =>
      columns.set(column, [...(columns.get(column) ?? []), { id: key, next }]);
    for (const key of changed) add(0, key, "");
    for (const a of affected)
      add(-Math.min(4, a.distance), a.id, towards(byPath.get(a.id)!));
    for (const [key, use] of uses)
      if (!visible.has(key) && !hidden(key)) add(use.distance, key, use.from);
    const data = [...changed, ...affected.map((a) => a.id), ...uses.keys()]
      .filter((key) => STORES.includes(lookup.get(key)!.kind))
      .concat(result.tables);
    return {
      changed,
      affected,
      columns: [...columns].sort((a, b) => a[0] - b[0]),
      data: [...new Set(data)],
      files: [
        ...new Set(
          affected
            .map((a) => lookup.get(a.id)!.path)
            .filter(Boolean) as string[],
        ),
      ],
      uses: uses.size,
    };
  }, [result, graph, lookup]);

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
      const start = TOP + ((tallest - rows) * (BOX.h + BOX.gapY)) / 2;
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
          ? "THE CHANGE"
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
  }, [model, open, lookup]);

  // Hovering a box lights the chain that ties it to the change.
  const chain = React.useMemo(() => {
    const ids = new Set<string>();
    let at = hover;
    while (at && !ids.has(at) && view?.boxes.has(at)) {
      ids.add(at);
      at = view.boxes.get(at)!.next;
    }
    return ids;
  }, [hover, view]);

  const colors = light
    ? { bg: "#f5f1e8", card: "#ffffff", text: "#1f2a37", muted: "#6a6455" }
    : { bg: "#12161c", card: "#1d232b", text: "#ece5d6", muted: "#a69f8f" };
  const tone = (side: number) =>
    side < 0 ? "#b0852f" : side > 0 ? "#5580a8" : "#b4474f";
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
      void exportDrawing(made, format).catch((e) => setState(e.message));
  };

  const found = query.trim().toLowerCase();
  const matches = found
    ? graph.nodes
        .filter(
          (n) =>
            !["domain", "package"].includes(n.kind) &&
            !(n.is_external && !STORES.includes(n.kind)) &&
            (n.qualname || n.name).toLowerCase().includes(found),
        )
        .sort((a, b) => a.name.length - b.name.length)
        .slice(0, 8)
    : [];
  function analyse(key: string) {
    setQuery("");
    setSource("symbol");
    setTarget(key);
    setRun((v) => v + 1);
  }

  const risk = result?.risk ?? 0;
  const level = risk >= 65 ? "High" : risk >= 35 ? "Medium" : "Low";
  const riskColor = risk >= 65 ? "#b4474f" : risk >= 35 ? "#b0852f" : "#5a8a6c";
  const subject = model
    ? model.changed.length === 1
      ? lookup.get(model.changed[0])!.name
      : plural(model.changed.length, "changed symbol")
    : (lookup.get(target)?.name ?? "");
  const entries = result?.entries.filter((key) => lookup.has(key)) ?? [];
  const tests = result?.tests.filter((key) => lookup.has(key)) ?? [];
  const reasons = model
    ? [
        model.affected.length
          ? `${plural(model.affected.length, "symbol")} depend on it`
          : "nothing else calls it",
        entries.length
          ? `it reaches ${plural(entries.length, "entry point")}`
          : "no entry point reaches it",
        tests.length
          ? `${plural(tests.length, "test")} cover it`
          : "no test reaches it",
        ...(model.affected.some((a) => a.confidence < 0.7)
          ? ["some links are inferred"]
          : []),
      ]
    : [];
  const chips = (keys: string[]) =>
    keys.map((key) => (
      <button key={key} onClick={() => pick(key)}>
        {lookup.get(key)?.name ?? key}
      </button>
    ));

  return (
    <div className="impact">
      <div className="impact-bar">
        <div className="impact-search">
          <input
            type="search"
            aria-label="Symbol to change"
            placeholder="Pick what you want to change…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && matches[0]) analyse(matches[0].id);
              if (e.key === "Escape") setQuery("");
            }}
          />
          {matches.length > 0 && (
            <div className="impact-matches">
              {matches.map((n) => (
                <button key={n.id} onClick={() => analyse(n.id)}>
                  <b>{n.name}</b>
                  <small>
                    {n.kind.replace("_", " ")} · {n.path}
                  </small>
                </button>
              ))}
            </div>
          )}
        </div>
        <button
          className="impact-run"
          data-guide="simulate"
          disabled={!target && !(diff || base)}
          onClick={() => {
            if (source === "symbol" && analysable(id)) setTarget(id);
            setRun((v) => v + 1);
          }}
        >
          Simulate change
        </button>
        {analysable(id) && id !== target && (
          <button onClick={() => analyse(id)}>
            Analyse {clip(lookup.get(id)!.name, 20)} instead
          </button>
        )}
        <span className="arch-spacer" />
        {view && (
          <>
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
          </>
        )}
      </div>
      <div className="impact-tries">
        <span>Try:</span>
        {suggestions.map((n) => (
          <button
            key={n.id}
            aria-pressed={source === "symbol" && target === n.id}
            onClick={() => analyse(n.id)}
          >
            {n.name}
          </button>
        ))}
        <details className="impact-diff">
          <summary>From Git or a diff</summary>
          <div>
            <label>
              Base revision
              <input
                value={base}
                placeholder="HEAD~1"
                onChange={(e) => setBase(e.target.value)}
              />
            </label>
            <label>
              Head revision
              <input
                value={head}
                placeholder="HEAD"
                onChange={(e) => setHead(e.target.value)}
              />
            </label>
            <textarea
              aria-label="Paste a diff"
              placeholder="…or paste a unified git diff"
              value={diff}
              onChange={(e) => setDiff(e.target.value)}
            />
            <button
              disabled={!diff && !base}
              onClick={() => {
                setSource("diff");
                setRun((v) => v + 1);
              }}
            >
              Analyse this change
            </button>
          </div>
        </details>
      </div>
      {state && (
        <p className="impact-state" role="status">
          {state}
        </p>
      )}
      <div className="impact-body" ref={host}>
        {model && view && result && (
          <>
            <div className="impact-cards">
              <div
                className="impact-risk"
                style={
                  {
                    "--risk": risk * 3.6 + "deg",
                    "--tone": riskColor,
                  } as React.CSSProperties
                }
              >
                <i>
                  <b>{risk}</b>
                </i>
                <div>
                  <strong>{level} risk</strong>
                  <small>{reasons.join(" · ")}</small>
                </div>
              </div>
              <div>
                <b>{model.affected.length}</b>
                <span>could break</span>
                <small>in {plural(model.files.length, "file")}</small>
              </div>
              <div>
                <b>{entries.length}</b>
                <span>to retest</span>
                <small>entry points</small>
              </div>
              <div>
                <b>{model.data.length}</b>
                <span>data stores</span>
                <small>read or written</small>
              </div>
              <div className={tests.length ? "" : "warn"}>
                <b>{tests.length}</b>
                <span>tests</span>
                <small>
                  {tests.length ? "reach this code" : "none reach this code"}
                </small>
              </div>
            </div>
            <p className="impact-summary">
              Changing <b>{subject}</b>{" "}
              {model.affected.length
                ? `can affect ${plural(model.affected.length, "symbol")} in ${plural(model.files.length, "file")}`
                : "affects no other code"}
              {entries.length
                ? `, including ${entries
                    .slice(0, 2)
                    .map((key) => lookup.get(key)!.name)
                    .join(" and ")}`
                : ""}
              . {model.data.length ? "It touches stored data. " : ""}
              {tests.length ? "" : "Add a test before you change it."}
            </p>
            <div className="impact-canvas">
              <svg
                key={result.changed.join() + run}
                ref={drawing}
                xmlns="http://www.w3.org/2000/svg"
                viewBox={`0 0 ${view.width} ${view.height}`}
                width={view.width * scale}
                height={view.height * scale}
                fontFamily="Avenir Next, Segoe UI, system-ui, sans-serif"
                role="group"
                aria-label={`Impact of changing ${subject}`}
              >
                <rect
                  width={view.width}
                  height={view.height}
                  fill={colors.bg}
                />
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
                      stroke={tone(Math.sign(b.column))}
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
                      onDoubleClick={() => analyse(b.id)}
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
                        stroke={store ? "#5a8a6c" : tone(side)}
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
            <div className="impact-lists">
              {entries.length > 0 && (
                <div>
                  <h3>Retest these entry points</h3>
                  {chips(entries.slice(0, 12))}
                </div>
              )}
              {model.data.length > 0 && (
                <div>
                  <h3>Data involved</h3>
                  {chips(model.data.slice(0, 12))}
                </div>
              )}
              {tests.length > 0 && (
                <div>
                  <h3>Tests to run</h3>
                  {chips(tests.slice(0, 12))}
                </div>
              )}
            </div>
          </>
        )}
        {!target && !model && (
          <p className="arch-empty">No functions to analyse in this project.</p>
        )}
      </div>
    </div>
  );
}
