import React from "react";
import { api, type Atlas, type Node } from "../../lib/client";
import type { components } from "../../api/schema";
import {
  escapeXml,
  exportDrawing,
  registerDiagram,
} from "../../lib/diagramExport";
import SymbolPicker from "../../components/SymbolPicker";
import type { Story } from "../../city/CityStage";
import "./path-view.css";

type Route = components["schemas"]["Route"];

const STORES = ["table", "datafile"];
const SKIP = ["CONTAINS", "CO_CHANGES", "IMPORTS"];
// How each relationship reads, forwards and when travelled backwards.
const VERBS: Record<string, [string, string]> = {
  CALLS: ["calls", "is called by"],
  ROUTES_TO: ["is handled by", "handles"],
  WRITES: ["writes", "is written by"],
  READS: ["reads", "is read by"],
  PERFORMS: ["performs", "is performed by"],
  CALLS_PROGRAM: ["transfers to", "is started by"],
  EXECUTES: ["runs", "is run by"],
  COPIES: ["includes", "is included by"],
  INSTANTIATES: ["creates", "is created by"],
  INHERITS: ["extends", "is extended by"],
  MAPS_TO: ["is stored in", "stores"],
};

/** Entry points paired with the first data store each one reaches. */
function journeys(graph: Atlas) {
  const lookup = new Map(graph.nodes.map((n) => [n.id, n]));
  const out = new Map<string, { to: string; kind: string }[]>();
  for (const e of graph.edges) {
    if (SKIP.includes(e.kind)) continue;
    out.set(e.src, [...(out.get(e.src) ?? []), { to: e.dst, kind: e.kind }]);
  }
  const found: { from: Node; to: Node; writes: boolean }[] = [];
  const entries = graph.nodes.filter(
    (n) => n.is_entry_point && n.layer !== "test",
  );
  for (const from of entries.slice(0, 60)) {
    const seen = new Set([from.id]);
    const queue = [from.id];
    let read: Node | undefined;
    let write: Node | undefined;
    while (queue.length && !write && seen.size < 500)
      for (const step of out.get(queue.shift()!) ?? []) {
        const node = lookup.get(step.to);
        if (!node || seen.has(step.to)) continue;
        seen.add(step.to);
        queue.push(step.to);
        if (!STORES.includes(node.kind)) continue;
        if (step.kind === "WRITES") write ??= node;
        else read ??= node;
      }
    if (write || read)
      found.push({ from, to: (write ?? read)!, writes: !!write });
  }
  // Requests that change data are the ones worth following first.
  return found.sort((a, b) => Number(b.writes) - Number(a.writes)).slice(0, 5);
}

export default function Routing({
  graph,
  repo,
  id,
  pick,
  highlight,
  tell,
}: {
  graph: Atlas;
  repo: string;
  id: string;
  pick: (id: string) => void;
  highlight: (ids: string[]) => void;
  /** Lets the city show the way. */
  tell: (story: Story) => void;
}) {
  const lookup = React.useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const suggested = React.useMemo(() => journeys(graph), [graph]);
  const usable = (key: string) =>
    !!lookup.get(key) && !["domain", "package"].includes(lookup.get(key)!.kind);
  const [from, setFrom] = React.useState(() =>
    usable(id) ? id : (suggested[0]?.from.id ?? ""),
  );
  const [to, setTo] = React.useState(() =>
    usable(id) ? "" : (suggested[0]?.to.id ?? ""),
  );
  const [routes, setRoutes] = React.useState<Route[]>();
  const [shown, setShown] = React.useState(0);
  const [state, setState] = React.useState("");

  React.useEffect(() => {
    if (!from || !to) return;
    let live = true;
    setState("Finding the way…");
    api
      .GET("/paths", { params: { query: { repo, from, to } } })
      .then((r) => {
        if (!live) return;
        if (!r.data) throw Error("The route could not be worked out.");
        setRoutes(r.data);
        setShown(0);
        setState(r.data.length ? "" : "Nothing connects these two.");
        highlight(r.data[0]?.nodes ?? []);
      })
      .catch((e) => live && setState(e.message));
    return () => {
      live = false;
    };
  }, [repo, from, to]);

  const route = routes?.[shown];
  React.useEffect(() => {
    tell({ kind: "route", ids: route?.nodes ?? [] });
  }, [route]);
  const name = (key: string) => lookup.get(key)?.name ?? key;
  const hops =
    route?.steps.map((edge, i) => {
      const forward = edge.src === route.nodes[i];
      const verb = VERBS[edge.kind] ?? [
        edge.kind.toLowerCase().replaceAll("_", " "),
        "is linked from",
      ];
      return {
        verb: verb[forward ? 0 : 1],
        line: edge.evidence?.[0],
        sure: edge.confidence >= 0.7,
      };
    }) ?? [];

  const drawing = React.useCallback(() => {
    if (!route) return null;
    const light = document.body.classList.contains("light");
    const ink = light
      ? { bg: "#f5f1e8", card: "#fffdf8", text: "#1f2a37", soft: "#6a6455" }
      : { bg: "#12161c", card: "#1d232b", text: "#ece5d6", soft: "#a69f8f" };
    const width = 640,
      step = 116,
      height = route.nodes.length * step;
    const cards = route.nodes.map((key, i) => {
      const node = lookup.get(key);
      const y = 20 + i * step;
      const hop = hops[i];
      return `<g data-node="${escapeXml(key)}"><title>${escapeXml(node?.qualname ?? key)}</title><rect x="40" y="${y}" width="560" height="56" rx="4" fill="${ink.card}" stroke="#9a7434"/><text x="60" y="${y + 24}" font-weight="700" fill="${ink.text}">${escapeXml(name(key))}</text><text x="60" y="${y + 44}" font-size="11" fill="${ink.soft}">${escapeXml((node?.path ?? node?.kind ?? "") + (node?.path ? ":" + node.start_line : ""))}</text></g>${
        hop
          ? `<path data-src="${escapeXml(key)}" data-dst="${escapeXml(route.nodes[i + 1])}" d="M80 ${y + 56} V ${y + step}" stroke="#9a7434" stroke-width="2" fill="none"/><text x="98" y="${y + 90}" fill="${ink.soft}">${escapeXml(hop.verb)}${hop.line ? " · line " + hop.line.line : ""}</text>`
          : ""
      }`;
    });
    return {
      svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="Avenir Next, Segoe UI, system-ui, sans-serif" font-size="14"><rect width="${width}" height="${height}" fill="${ink.bg}"/>${cards.join("")}</svg>`,
      width,
      height,
      name: `${name(route.nodes[0])} to ${name(route.nodes[route.nodes.length - 1])}`,
    };
  }, [route, lookup]);
  React.useEffect(() => registerDiagram(drawing), [drawing]);

  return (
    <div className="paths">
      <div className="paths-bar">
        <SymbolPicker
          label="From"
          value={from}
          graph={graph}
          onPick={setFrom}
        />
        <button
          className="paths-swap"
          aria-label="Swap start and destination"
          title="Swap"
          onClick={() => {
            setFrom(to);
            setTo(from);
          }}
        >
          ⇄
        </button>
        <SymbolPicker label="To" value={to} graph={graph} onPick={setTo} />
      </div>
      {suggested.length > 0 && (
        <div className="paths-tries">
          <span>From request to data:</span>
          {suggested.map((j) => (
            <button
              key={j.from.id}
              aria-pressed={from === j.from.id && to === j.to.id}
              onClick={() => {
                setFrom(j.from.id);
                setTo(j.to.id);
              }}
            >
              {j.from.name} → {j.to.name}
            </button>
          ))}
        </div>
      )}
      {state && <p role="status">{state}</p>}
      {!from || !to ? (
        <p className="paths-empty">
          Choose where to start and where to end to see every step between them,
          with the line of code that makes each one.
        </p>
      ) : (
        route && (
          <>
            <div className="paths-head">
              {routes!.length > 1 && (
                <div className="segmented" role="group" aria-label="Routes">
                  {routes!.map((r, i) => (
                    <button
                      key={i}
                      aria-pressed={i === shown}
                      onClick={() => {
                        setShown(i);
                        highlight(r.nodes);
                      }}
                    >
                      Route {i + 1} · {r.steps.length}{" "}
                      {r.steps.length === 1 ? "step" : "steps"}
                    </button>
                  ))}
                </div>
              )}
              <span className="arch-spacer" />
              <div
                className="segmented"
                role="group"
                aria-label="Export diagram"
              >
                {(["svg", "png", "html"] as const).map((f) => (
                  <button
                    key={f}
                    onClick={() => {
                      const made = drawing();
                      if (made)
                        void exportDrawing(made, f).catch((e) =>
                          setState(e.message),
                        );
                    }}
                  >
                    {f.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
            {!route.directed && (
              <p className="paths-note">
                Nothing calls from the start to the destination, so this shows
                how the two are connected. Some steps run backwards.
              </p>
            )}
            <ol className="paths-route">
              {route.nodes.map((key, i) => {
                const node = lookup.get(key);
                const hop = hops[i];
                return (
                  <li key={key + i}>
                    <button className="paths-stop" onClick={() => pick(key)}>
                      <small>{node?.kind.replace("_", " ")}</small>
                      <b>{node?.name ?? key}</b>
                      <span>
                        {node?.path
                          ? node.path + ":" + node.start_line
                          : node?.kind === "table" || node?.kind === "datafile"
                            ? "data store"
                            : "outside the project"}
                      </span>
                    </button>
                    {hop && (
                      <div className={"paths-hop" + (hop.sure ? "" : " guess")}>
                        <em>
                          {hop.verb}
                          {hop.line ? ` · line ${hop.line.line}` : ""}
                          {hop.sure ? "" : " · inferred"}
                        </em>
                        {hop.line?.snippet && <code>{hop.line.snippet}</code>}
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
          </>
        )
      )}
    </div>
  );
}
