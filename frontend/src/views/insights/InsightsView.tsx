import React from "react";
import type { Atlas, Node } from "../../lib/client";
import type { components } from "../../api/schema";
import { fileName } from "../../lib/names";
import type { Gist } from "../../lib/gist";
import { Abilities, Ideas, Journey } from "../../components/About";
import "./insights-view.css";

type Model = components["schemas"]["Architecture"];

const LANGUAGES: Record<string, [string, string]> = {
  py: ["Python", "#b0852f"],
  java: ["Java", "#6f8f5a"],
  ts: ["TypeScript / JavaScript", "#4f7fa8"],
  sol: ["Solidity", "#7a78a8"],
  cbl: ["COBOL", "#95678a"],
  jcl: ["JCL", "#b8674f"],
  f: ["FORTRAN", "#4a8b8a"],
};
const CALLABLE = ["function", "method", "paragraph"];
const STORES = ["table", "datafile"];

const plural = (n: number, one: string, many = one + "s") =>
  `${n.toLocaleString("en")} ${n === 1 ? one : many}`;
const list = (names: string[], extra = 0) => {
  const shown = extra > 0 ? [...names, `${extra} more`] : names;
  return shown.length < 2
    ? (shown[0] ?? "")
    : shown.slice(0, -1).join(", ") + " and " + shown[shown.length - 1];
};

/** Everything on this page is counted from the graph; nothing is estimated. */
function summarise(graph: Atlas) {
  const lookup = new Map(graph.nodes.map((n) => [n.id, n]));
  const files = new Map<string, { lang: string; lines: number }>();
  for (const n of graph.nodes) {
    if (!n.path || !LANGUAGES[n.lang]) continue;
    const file = files.get(n.path) ?? { lang: n.lang, lines: 0 };
    file.lines = Math.max(file.lines, n.end_line ?? 0);
    files.set(n.path, file);
  }
  const languages = new Map<string, number>();
  for (const f of files.values())
    languages.set(f.lang, (languages.get(f.lang) ?? 0) + f.lines);

  const code = graph.nodes.filter(
    (n) => CALLABLE.includes(n.kind) && n.layer !== "test",
  );
  const risky = [...code]
    .map((n) => ({
      node: n,
      score:
        (1 + (n.metrics?.complexity ?? 0)) * (1 + (n.metrics?.fan_in ?? 0)),
    }))
    // Used in one place, a function is risky for that place only.
    .filter(
      ({ node }) =>
        (node.metrics?.fan_in ?? 0) > 1 && (node.metrics?.complexity ?? 0) > 2,
    )
    .sort((a, b) => b.score - a.score || a.node.id.localeCompare(b.node.id))
    .slice(0, 6);

  const access = new Map<string, { writes: Set<string>; reads: Set<string> }>();
  for (const e of graph.edges) {
    const store = lookup.get(e.dst);
    if (!store || !STORES.includes(store.kind)) continue;
    if (e.kind !== "READS" && e.kind !== "WRITES") continue;
    const entry = access.get(e.dst) ?? {
      writes: new Set<string>(),
      reads: new Set<string>(),
    };
    entry[e.kind === "WRITES" ? "writes" : "reads"].add(e.src);
    access.set(e.dst, entry);
  }
  const stores = [...access]
    .map(([id, a]) => ({ node: lookup.get(id)!, ...a }))
    .sort(
      (a, b) =>
        // Stores that are both written and read matter most.
        Math.min(b.writes.size, b.reads.size) -
          Math.min(a.writes.size, a.reads.size) ||
        b.writes.size + b.reads.size - (a.writes.size + a.reads.size) ||
        a.node.name.localeCompare(b.node.name),
    );

  return {
    lookup,
    files: files.size,
    lines: [...languages.values()].reduce((a, b) => a + b, 0),
    languages: [...languages].sort((a, b) => b[1] - a[1]),
    entries: graph.nodes.filter((n) => n.is_entry_point && n.layer !== "test"),
    risky,
    stores,
    tested: code.filter((n) => (n.metrics?.test_refs ?? 0) > 0).length,
    callable: code.length,
    unused: code.filter((n) => n.is_dead),
    inferred: graph.edges.filter((e) => e.confidence < 0.7).length,
  };
}

export default function InsightsView({
  repo,
  name,
  revision,
  gist,
  graph,
  go,
  onImpact,
  onTrace,
  pick,
}: {
  repo: string;
  name: string;
  revision: number;
  gist: Gist | null | undefined;
  graph: Atlas;
  go: (view: string) => void;
  onImpact: (n: Node) => void;
  onTrace: (n: Node) => void;
  pick: (n: Node) => void;
}) {
  const facts = React.useMemo(() => summarise(graph), [graph]);
  const pickId = (id: string) => {
    const n = facts.lookup.get(id);
    if (n) pick(n);
  };
  const [model, setModel] = React.useState<Model>();
  const [cycles, setCycles] = React.useState<string[][]>();
  const [gap, setGap] = React.useState("");
  React.useEffect(() => {
    const controller = new AbortController();
    setModel(undefined);
    setCycles(undefined);
    setGap("");
    const get = (path: string) =>
      fetch(`/api/repos/${encodeURIComponent(repo)}/${path}`, {
        signal: controller.signal,
      }).then((r) => (r.ok ? r.json() : Promise.reject()));
    get("architecture?full=true")
      .then(setModel)
      .catch(() => {});
    get("dependency-cycles")
      .then(setCycles)
      .catch(() => {});
    get("stats")
      .then((stats: components["schemas"]["Stats"]) => setGap(stats.gap))
      .catch(() => {});
    return () => controller.abort();
  }, [repo, revision]);

  const external = model?.components.filter((c) => c.tier === "external") ?? [];

  const tiles: [string, number, string][] = [
    ["Files", facts.files, "parsed from source"],
    ["Symbols", graph.nodes.length, "functions, programs, tables"],
    ["Links", graph.edges.length, "calls, data and imports"],
    ["Entry points", facts.entries.length, "routes, jobs, transactions"],
    ["Data stores", facts.stores.length, "tables and files"],
    ["External systems", external.length, "libraries and platforms"],
  ];
  const share = facts.callable
    ? Math.round((100 * facts.tested) / facts.callable)
    : 0;
  const names = (ids: Set<string>) =>
    [...ids].slice(0, 3).map((id) => {
      const n = facts.lookup.get(id)!;
      return (
        <button key={id} className="insight-link" onClick={() => pick(n)}>
          {n.name}
        </button>
      );
    });

  return (
    <div className="insights">
      <section className="insight-hero" aria-label="Summary">
        <div>
          <h2>What {name} is about</h2>
          {gist ? (
            <>
              <p>{gist.about}</p>
              <p className="insight-shape">
                {gist.shape}
                {gist.source && ` The opening is from its ${gist.source}.`}
              </p>
            </>
          ) : (
            <p role="status">
              {gist === null
                ? "The summary could not be made. Check the connection."
                : "Reading what this project is about…"}
            </p>
          )}
          {gap && <p className="insight-gap">{gap}</p>}
          <div className="insight-actions">
            <button className="primary" onClick={() => go("Architecture")}>
              See the architecture
            </button>
            <button onClick={() => go("3D Map")}>Open the 3D map</button>
            <button onClick={() => go("Impact")}>Check a change</button>
          </div>
        </div>
        {facts.languages.length > 0 && (
          <div className="insight-languages">
            <div
              role="img"
              aria-label={facts.languages
                .map(([l, n]) => `${LANGUAGES[l][0]} ${n} lines`)
                .join(", ")}
            >
              {facts.languages.map(([l, lines]) => (
                <i
                  key={l}
                  style={{ flex: lines, background: LANGUAGES[l][1] }}
                />
              ))}
            </div>
            {facts.languages.map(([l, lines]) => (
              <span key={l}>
                <i style={{ background: LANGUAGES[l][1] }} />
                {LANGUAGES[l][0]}
                <b>{Math.round((100 * lines) / facts.lines)}%</b>
              </span>
            ))}
          </div>
        )}
      </section>

      {!!gist?.ideas?.length && (
        <section className="insight-gist" aria-label="The main ideas">
          <h2>The main ideas</h2>
          <p>
            The things this project is about, and what the code does with them.
          </p>
          <Ideas gist={gist} pick={pickId} />
        </section>
      )}
      {gist && !!(gist.does?.length || gist.journey?.length) && (
        <div className="insight-grid insight-gist">
          {!!gist.does?.length && (
            <section aria-label="What it does">
              <h2>What it does</h2>
              <Abilities gist={gist} pick={pickId} />
            </section>
          )}
          {!!gist.journey?.length && (
            <section aria-label="How work moves through it">
              <h2>How work moves through it</h2>
              <Journey gist={gist} pick={pickId} />
            </section>
          )}
        </div>
      )}
      {!!gist?.tools?.length && (
        <section className="insight-gist" aria-label="Built with">
          <h2>Built with</h2>
          <p className="gist-tools">
            {gist.tools.map((t, i) => (
              <React.Fragment key={t.name}>
                {i > 0 && " · "}
                <b>{t.name}</b> {t.text.charAt(0).toLowerCase()}
                {t.text.slice(1).replace(/\.$/, "")}
              </React.Fragment>
            ))}
          </p>
        </section>
      )}

      <div className="insight-tiles">
        {tiles.map(([title, value, hint]) => (
          <div key={title}>
            <b>{value.toLocaleString("en")}</b>
            <span>{title}</span>
            <small>{hint}</small>
          </div>
        ))}
      </div>

      <div className="insight-grid">
        <section aria-label="Riskiest code">
          <h2>Change these with care</h2>
          <p>Complex code that more than one place uses, the riskiest first.</p>
          {facts.risky.map(({ node }) => (
            <div key={node.id} className="insight-row">
              <button className="insight-link" onClick={() => pick(node)}>
                {node.name}
              </button>
              <small>
                {fileName(node.path)} · complexity{" "}
                {node.metrics?.complexity ?? 0} · used by{" "}
                {node.metrics?.fan_in ?? 0}
              </small>
              <button
                aria-label={"Change report for " + node.name}
                onClick={() => onImpact(node)}
              >
                Report
              </button>
            </div>
          ))}
          {!facts.risky.length && (
            <p>
              Nothing stands out: no complex code is used in more than one
              place.
            </p>
          )}
        </section>

        <section aria-label="Entry points">
          <h2>Start reading here</h2>
          <p>Follow a request from where it arrives.</p>
          {facts.entries.slice(0, 6).map((node) => (
            <div key={node.id} className="insight-row">
              <button className="insight-link" onClick={() => pick(node)}>
                {node.name}
              </button>
              <small>{fileName(node.path)}</small>
              <button onClick={() => onTrace(node)}>Trace</button>
            </div>
          ))}
          {facts.entries.length > 6 && (
            <p>
              {facts.entries.length - 6} more in the sidebar under Landmarks.
            </p>
          )}
          {!facts.entries.length && <p>No entry points were detected.</p>}
        </section>

        <section aria-label="Data">
          <h2>Who touches the data</h2>
          <p>What writes each store, and what reads it.</p>
          {facts.stores.slice(0, 5).map((s) => (
            <div key={s.node.id} className="insight-data">
              <button className="insight-link" onClick={() => pick(s.node)}>
                {s.node.name}
              </button>
              {s.writes.size > 0 && (
                <small>
                  written by {names(s.writes)}
                  {s.writes.size > 3 ? ` +${s.writes.size - 3}` : ""}
                </small>
              )}
              {s.reads.size > 0 && (
                <small>
                  read by {names(s.reads)}
                  {s.reads.size > 3 ? ` +${s.reads.size - 3}` : ""}
                </small>
              )}
            </div>
          ))}
          {!facts.stores.length && <p>No database or file access was found.</p>}
        </section>

        <section aria-label="Health">
          <h2>Health</h2>
          <p>Signals worth a look before modernising.</p>
          <dl>
            <dt>Functions reached by a test</dt>
            <dd className={share < 40 ? "warn" : ""}>{share}%</dd>
            <dt>Circular dependencies</dt>
            <dd className={cycles?.length ? "warn" : ""}>
              {cycles ? cycles.length : "…"}
            </dd>
            <dt>Possibly unused functions</dt>
            <dd>{facts.unused.length.toLocaleString("en")}</dd>
            <dt>Links inferred rather than proven</dt>
            <dd>
              {graph.edges.length
                ? Math.round((100 * facts.inferred) / graph.edges.length)
                : 0}
              %
            </dd>
          </dl>
          {facts.unused.slice(0, 4).map((n) => (
            <button key={n.id} className="insight-link" onClick={() => pick(n)}>
              {n.name}
            </button>
          ))}
          <p>
            <button className="insight-link" onClick={() => go("Trust")}>
              How accurate is this? See precision and recall
            </button>
          </p>
        </section>
      </div>
    </div>
  );
}
