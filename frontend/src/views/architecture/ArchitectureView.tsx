import React from "react";
import type { Atlas, Node } from "../../lib/client";
import type { components } from "../../api/schema";
import {
  escapeXml,
  exportDrawing,
  registerDiagram,
} from "../../lib/diagramExport";
import "./architecture-view.css";

type Model = components["schemas"]["Architecture"];
type Component = components["schemas"]["Component"];
type Box = { c: Component; x: number; y: number };

const CARD = { w: 188, h: 58, gapX: 20, gapY: 22 };
const GUTTER = 168;
const TIER_PAD = 26;
export const tierColors: Record<string, string> = {
  entry: "#b0852f",
  interface: "#5580a8",
  service: "#95678a",
  data: "#4a8b8a",
  shared: "#8c8577",
  stores: "#5a8a6c",
  external: "#b8674f",
  callers: "#b0852f",
  inside: "#5580a8",
  callees: "#5a8a6c",
};
const UPSTREAM = "#b0852f";
const DOWNSTREAM = "#5580a8";

function observeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.body, {
    attributes: true,
    attributeFilter: ["class"],
  });
  return () => observer.disconnect();
}
const isLight = () => document.body.classList.contains("light");

function clip(text: string, length: number) {
  return text.length > length ? text.slice(0, length - 1) + "…" : text;
}

/** Rows follow the tiers; ordering inside a row reduces edge crossings. */
function layout(model: Model, width: number) {
  const perRow = Math.max(
    2,
    Math.floor((width - GUTTER - 24) / (CARD.w + CARD.gapX)),
  );
  const rows = model.tiers.map((t) => ({
    tier: t,
    items: model.components.filter((c) => c.tier === t.id),
  }));
  const place = new Map<string, number>();
  rows.forEach((r) => r.items.forEach((c, i) => place.set(c.id, i)));
  for (let pass = 0; pass < 3; pass++) {
    for (const row of rows) {
      const score = (c: Component) => {
        const near = model.links.flatMap((l) =>
          l.src === c.id
            ? [place.get(l.dst)]
            : l.dst === c.id
              ? [place.get(l.src)]
              : [],
        ) as number[];
        return near.length
          ? near.reduce((a, b) => a + b, 0) / near.length
          : place.get(c.id)!;
      };
      const scores = new Map(row.items.map((c) => [c.id, score(c)]));
      row.items.sort((a, b) => scores.get(a.id)! - scores.get(b.id)!);
      row.items.forEach((c, i) => place.set(c.id, i));
    }
  }
  const columns = Math.min(
    perRow,
    Math.max(1, ...rows.map((r) => r.items.length)),
  );
  const total = Math.max(760, GUTTER + columns * (CARD.w + CARD.gapX) + 24);
  const boxes = new Map<string, Box>();
  let y = 16;
  const bands = rows.map(({ tier, items }) => {
    const lines = Math.max(1, Math.ceil(items.length / perRow));
    const height = lines * (CARD.h + CARD.gapY) - CARD.gapY + TIER_PAD * 2;
    items.forEach((c, i) => {
      const line = Math.floor(i / perRow);
      const inLine = Math.min(perRow, items.length - line * perRow);
      const used = inLine * (CARD.w + CARD.gapX) - CARD.gapX;
      boxes.set(c.id, {
        c,
        x:
          GUTTER +
          (total - GUTTER - used) / 2 +
          (i % perRow) * (CARD.w + CARD.gapX),
        y: y + TIER_PAD + line * (CARD.h + CARD.gapY),
      });
    });
    const band = { tier, y, height };
    y += height + 12;
    return band;
  });
  return { boxes, bands, width: total, height: y + 4 };
}

function curve(a: Box, b: Box) {
  const ax = a.x + CARD.w / 2;
  const bx = b.x + CARD.w / 2;
  if (Math.abs(a.y - b.y) < 4) {
    const lift = 24 + Math.min(40, Math.abs(bx - ax) / 12);
    return `M ${ax} ${a.y} C ${ax} ${a.y - lift}, ${bx} ${b.y - lift}, ${bx} ${b.y - 2}`;
  }
  const down = b.y > a.y;
  const from = down ? a.y + CARD.h : a.y;
  const to = down ? b.y - 2 : b.y + CARD.h + 2;
  const bend = Math.max(30, Math.abs(to - from) / 2) * (down ? 1 : -1);
  return `M ${ax} ${from} C ${ax} ${from + bend}, ${bx} ${to - bend}, ${bx} ${to}`;
}

/** Everything reachable from `start`, following links one way. */
function reach(model: Model, start: string, forward: boolean) {
  const seen = new Set<string>();
  const todo = [start];
  while (todo.length) {
    const at = todo.pop()!;
    for (const l of model.links) {
      const [from, to] = forward ? [l.src, l.dst] : [l.dst, l.src];
      if (from === at && !seen.has(to) && to !== start) {
        seen.add(to);
        todo.push(to);
      }
    }
  }
  return seen;
}

export default function ArchitectureView({
  repo,
  name,
  revision,
  graph,
  selected,
  highlighted,
  onSelect,
  onTrace,
}: {
  highlighted: string[];
  repo: string;
  name: string;
  revision: number;
  graph?: Atlas;
  selected: string;
  onSelect: (n: Node) => void;
  onTrace: (n: Node) => void;
}) {
  const light = React.useSyncExternalStore(observeTheme, isLight);
  const [level, setLevel] = React.useState("components");
  const [focus, setFocus] = React.useState("");
  const [tests, setTests] = React.useState(false);
  const [model, setModel] = React.useState<Model>();
  const [error, setError] = React.useState("");
  const [hover, setHover] = React.useState("");
  const [pinned, setPinned] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [zoom, setZoom] = React.useState(0);
  const [width, setWidth] = React.useState(1100);
  const host = React.useRef<HTMLDivElement>(null);
  const drawing = React.useRef<SVGSVGElement>(null);
  const drag = React.useRef<[number, number]>();

  React.useEffect(() => {
    setFocus("");
    setPinned("");
    setQuery("");
  }, [repo]);
  // A filter belongs to the level it was typed on.
  React.useEffect(() => setQuery(""), [focus, level]);
  React.useEffect(() => {
    const controller = new AbortController();
    setError("");
    setModel(undefined);
    const query = new URLSearchParams({ level, focus, tests: String(tests) });
    fetch(`/api/repos/${encodeURIComponent(repo)}/architecture?${query}`, {
      signal: controller.signal,
    })
      .then((r) => {
        if (!r.ok) throw Error("The architecture view could not be generated.");
        return r.json();
      })
      .then(setModel)
      .catch((e) => !controller.signal.aborted && setError(e.message));
    return () => controller.abort();
  }, [repo, level, focus, tests, revision]);
  React.useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.max(320, entry.contentRect.width)),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const view = React.useMemo(
    () => (model ? layout(model, Math.max(width, 760)) : undefined),
    [model, width],
  );

  // Selecting code elsewhere (editor, search, tree) lights up its component.
  const located = React.useMemo(() => {
    if (!model || !selected) return "";
    const direct = model.components.find((c) => c.node_id === selected);
    if (direct) return direct.id;
    const node = graph?.nodes.find((n) => n.id === selected);
    if (!node) return "";
    if (node.kind === "table" || node.kind === "datafile") return "";
    return (
      model.components.find(
        (c) => c.tier !== "entry" && c.paths?.includes(node.path ?? ""),
      )?.id ?? ""
    );
  }, [model, selected, graph]);
  React.useEffect(() => setPinned(""), [selected]);
  // Symbols cited by a Copilot answer light up the components holding them.
  const cited = React.useMemo(() => {
    const found = new Set<string>();
    if (!model || !highlighted.length) return found;
    const ids = new Set(highlighted);
    const paths = new Set(
      graph?.nodes.filter((n) => ids.has(n.id) && n.path).map((n) => n.path),
    );
    for (const c of model.components)
      if (
        ids.has(c.node_id ?? "") ||
        (c.tier !== "entry" && c.paths?.some((p) => paths.has(p)))
      )
        found.add(c.id);
    return found;
  }, [model, highlighted, graph]);
  const needle = query.trim().toLowerCase();
  const matches = React.useMemo(
    () =>
      new Set(
        needle
          ? model?.components
              .filter((c) =>
                [c.label, c.detail, ...(c.paths ?? [])].some((v) =>
                  v?.toLowerCase().includes(needle),
                ),
              )
              .map((c) => c.id)
          : [],
      ),
    [model, needle],
  );
  // While filtering, only the pointer overrides what matches the words.
  // After drilling in, the pointer's old component no longer exists.
  const active =
    (needle ? [hover] : [hover, pinned, located]).find((key) =>
      model?.components.some((c) => c.id === key),
    ) ?? "";
  const marked = needle ? matches : cited;
  const marking = Boolean(needle) || cited.size > 0;
  const trace = React.useMemo(() => {
    if (!model || !active) return undefined;
    return {
      up: reach(model, active, false),
      down: reach(model, active, true),
    };
  }, [model, active]);

  React.useEffect(
    () =>
      registerDiagram(() => {
        const svg = drawing.current;
        if (!svg || !view) return null;
        const copy = svg.cloneNode(true) as SVGSVGElement;
        copy.setAttribute("width", String(view.width));
        copy.setAttribute("height", String(view.height));
        return {
          svg: new XMLSerializer().serializeToString(copy),
          width: view.width,
          height: view.height,
          name: name + " architecture",
        };
      }),
    [view, name],
  );

  const theme = light
    ? {
        bg: "#f5f1e8",
        card: "#ffffff",
        text: "#1f2a37",
        muted: "#6a6455",
        line: "#b9ad93",
        band: 0.09,
      }
    : {
        bg: "#12161c",
        card: "#1d232b",
        text: "#ece5d6",
        muted: "#a69f8f",
        line: "#6b675c",
        band: 0.13,
      };

  const scale = zoom || (view ? Math.min(1, width / view.width) : 1);

  function open(c: Component) {
    const node = graph?.nodes.find((n) => n.id === c.node_id);
    if (c.tier === "inside" || c.tier === "entry") {
      if (node) onTrace(node);
      return;
    }
    if (c.kind === "external" || !c.paths?.length) return;
    setPinned("");
    setFocus(c.id);
  }
  function choose(c: Component) {
    setPinned(c.id);
    const node = graph?.nodes.find((n) => n.id === c.node_id);
    if (node) onSelect(node);
  }

  const save = (format: "svg" | "png" | "html") => {
    const svg = drawing.current;
    if (!svg || !view) return;
    const copy = svg.cloneNode(true) as SVGSVGElement;
    copy.setAttribute("width", String(view.width));
    copy.setAttribute("height", String(view.height));
    void exportDrawing(
      {
        svg: new XMLSerializer().serializeToString(copy),
        width: view.width,
        height: view.height,
        name: name + " architecture",
      },
      format,
    ).catch((e) => setError(e.message));
  };

  const activeLabel = model?.components.find((c) => c.id === active)?.label;

  return (
    <div className="arch">
      <div className="arch-toolbar">
        {focus ? (
          <nav aria-label="Architecture breadcrumb" className="arch-crumbs">
            <button onClick={() => setFocus("")}>← {name}</button>
            <b title={model?.focus_label}>{model?.focus_label}</b>
          </nav>
        ) : (
          <div
            className="segmented"
            role="group"
            aria-label="Abstraction level"
          >
            {[
              ["overview", "Folders"],
              ["components", "Components"],
            ].map(([id, label]) => (
              <button
                key={id}
                aria-pressed={level === id}
                onClick={() => setLevel(id)}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        <label className="arch-check">
          <input
            type="checkbox"
            checked={tests}
            onChange={(e) => setTests(e.target.checked)}
          />
          Tests
          {!tests && model?.hidden_tests
            ? ` (${model.hidden_tests} hidden)`
            : ""}
        </label>
        <input
          type="search"
          className="arch-find"
          aria-label="Filter components"
          placeholder="Filter components"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span className="arch-spacer" />
        <div className="segmented" role="group" aria-label="Zoom">
          <button
            aria-label="Zoom out"
            onClick={() => setZoom(Math.max(0.3, scale / 1.2))}
          >
            −
          </button>
          <button onClick={() => setZoom(0)}>Fit</button>
          <button
            aria-label="Zoom in"
            onClick={() => setZoom(Math.min(2.5, scale * 1.2))}
          >
            +
          </button>
        </div>
        <div className="segmented" role="group" aria-label="Export diagram">
          {(["svg", "png", "html"] as const).map((f) => (
            <button
              key={f}
              disabled={!view}
              onClick={() => save(f)}
              title={"Export this diagram as " + f.toUpperCase()}
            >
              {f.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      <p className="arch-hint" aria-live="polite">
        {active && trace ? (
          <>
            <b>{activeLabel}</b> ·{" "}
            <span style={{ color: UPSTREAM }}>{trace.up.size} upstream</span>{" "}
            depend on it ·{" "}
            <span style={{ color: DOWNSTREAM }}>
              {trace.down.size} downstream
            </span>{" "}
            it relies on
          </>
        ) : needle ? (
          `${matches.size} of ${model?.components.length ?? 0} components match "${query.trim()}"`
        ) : (
          "Click a component to open its code. Double-click to drill in, then into its statements."
        )}
      </p>
      <div
        className="arch-canvas"
        ref={host}
        onPointerDown={(e) => {
          if (e.button === 0 && !(e.target as Element).closest("[data-node]"))
            drag.current = [e.clientX, e.clientY];
        }}
        onPointerMove={(e) => {
          if (!drag.current || !e.buttons) return;
          e.currentTarget.scrollBy(
            drag.current[0] - e.clientX,
            drag.current[1] - e.clientY,
          );
          drag.current = [e.clientX, e.clientY];
        }}
        onPointerUp={() => (drag.current = undefined)}
      >
        {error && <p role="alert">{error}</p>}
        {!model && !error && (
          <p className="arch-empty">Reading the architecture from source…</p>
        )}
        {model && !model.components.length && (
          <p className="arch-empty">No components were found at this level.</p>
        )}
        {view && model && model.components.length > 0 && (
          <svg
            ref={drawing}
            xmlns="http://www.w3.org/2000/svg"
            width={view.width * scale}
            height={view.height * scale}
            viewBox={`0 0 ${view.width} ${view.height}`}
            fontFamily="Avenir Next, Segoe UI, system-ui, sans-serif"
            role="img"
            aria-label={`Layered architecture of ${name}`}
            onClick={(e) => {
              if (!(e.target as Element).closest("[data-node]")) setPinned("");
            }}
          >
            <rect width={view.width} height={view.height} fill={theme.bg} />
            <defs>
              {[
                ["arrow", theme.line],
                ["arrow-up", UPSTREAM],
                ["arrow-down", DOWNSTREAM],
              ].map(([id, color]) => (
                <marker
                  key={id}
                  id={id}
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="7"
                  markerHeight="7"
                  markerUnits="userSpaceOnUse"
                  orient="auto-start-reverse"
                >
                  <path d="M0 0L10 5L0 10z" fill={color} />
                </marker>
              ))}
            </defs>
            {view.bands.map(({ tier, y, height }) => (
              <g key={tier.id}>
                <rect
                  x={8}
                  y={y}
                  width={view.width - 16}
                  height={height}
                  rx={3}
                  fill={tierColors[tier.id]}
                  fillOpacity={theme.band}
                  stroke={tierColors[tier.id]}
                  strokeOpacity={0.22}
                />
                <text
                  x={22}
                  y={y + TIER_PAD + 8}
                  fill={tierColors[tier.id]}
                  fontSize={13}
                  fontWeight={700}
                >
                  {tier.label}
                </text>
                <text
                  x={22}
                  y={y + TIER_PAD + 26}
                  fill={theme.muted}
                  fontSize={10.5}
                >
                  {clip(tier.hint, 28)}
                </text>
              </g>
            ))}
            {model.links.map((l) => {
              const a = view.boxes.get(l.src);
              const b = view.boxes.get(l.dst);
              if (!a || !b) return null;
              const down =
                trace &&
                (l.src === active || trace.down.has(l.src)) &&
                trace.down.has(l.dst);
              const up =
                trace &&
                (l.dst === active || trace.up.has(l.dst)) &&
                trace.up.has(l.src);
              const answered = !trace && marked.has(l.src) && marked.has(l.dst);
              const color =
                down || answered ? DOWNSTREAM : up ? UPSTREAM : theme.line;
              const label = `${a.c.label} → ${b.c.label}: ${l.count} ${l.kinds.join(", ").toLowerCase().replaceAll("_", " ")}`;
              return (
                <path
                  key={l.src + l.dst}
                  data-src={l.src}
                  data-dst={l.dst}
                  d={curve(a, b)}
                  fill="none"
                  stroke={color}
                  strokeWidth={Math.min(4, 1.2 + Math.log2(l.count) / 2.5)}
                  strokeOpacity={
                    trace
                      ? up || down
                        ? 0.95
                        : 0.07
                      : marking
                        ? answered
                          ? 0.95
                          : 0.12
                        : 0.5
                  }
                  markerEnd={`url(#${down ? "arrow-down" : up ? "arrow-up" : "arrow"})`}
                >
                  <title>{label}</title>
                </path>
              );
            })}
            {[...view.boxes.values()].map(({ c, x, y }) => {
              const role = !trace
                ? !marking
                  ? ""
                  : marked.has(c.id)
                    ? "down"
                    : "far"
                : c.id === active
                  ? "self"
                  : trace.down.has(c.id)
                    ? "down"
                    : trace.up.has(c.id)
                      ? "up"
                      : "far";
              const stroke =
                role === "up"
                  ? UPSTREAM
                  : role === "down" || role === "self"
                    ? DOWNSTREAM
                    : tierColors[c.tier];
              const facts = [
                c.symbols
                  ? `${c.symbols} symbol${c.symbols > 1 ? "s" : ""}`
                  : "",
                c.complexity > 1 ? `complexity ${c.complexity}` : "",
              ]
                .filter(Boolean)
                .join(" · ");
              const second = facts || c.detail || c.kind.replace("_", " ");
              return (
                <g
                  key={c.id}
                  data-node={c.id}
                  className="arch-card"
                  tabIndex={0}
                  role="button"
                  aria-label={`${c.label}, ${second}`}
                  opacity={role === "far" ? 0.28 : 1}
                  onMouseEnter={() => setHover(c.id)}
                  onMouseLeave={() => setHover("")}
                  onClick={() => choose(c)}
                  onDoubleClick={() => open(c)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") e.shiftKey ? open(c) : choose(c);
                  }}
                >
                  <title>{`${c.label}${c.detail ? " — " + c.detail : ""}`}</title>
                  <rect
                    x={x}
                    y={y}
                    width={CARD.w}
                    height={CARD.h}
                    rx={c.kind === "table" || c.kind === "datafile" ? 22 : 3}
                    fill={theme.card}
                    stroke={stroke}
                    strokeWidth={role === "self" ? 3 : 1.4}
                    strokeDasharray={
                      c.kind === "external" || c.kind === "collapsed"
                        ? "5 4"
                        : undefined
                    }
                  />
                  <rect
                    x={x}
                    y={y + 14}
                    width={4}
                    height={CARD.h - 28}
                    rx={2}
                    fill={tierColors[c.tier]}
                  />
                  <text
                    x={x + 16}
                    y={y + 25}
                    fill={theme.text}
                    fontSize={12.5}
                    fontWeight={600}
                    dangerouslySetInnerHTML={{
                      __html: escapeXml(clip(c.label, 23)),
                    }}
                  />
                  <text
                    x={x + 16}
                    y={y + 43}
                    fill={theme.muted}
                    fontSize={10.5}
                  >
                    {clip(second, 30)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>
    </div>
  );
}
