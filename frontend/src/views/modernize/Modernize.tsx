import React from "react";
import { api, type Atlas, type Node } from "../../lib/client";
import type { components } from "../../api/schema";
import { download } from "../../lib/diagramExport";
import type { Story } from "../../city/CityStage";
import "./modernize.css";

type Plan = components["schemas"]["Plan"];
type Contract = components["schemas"]["Contract"];

const CODE = ["function", "method", "paragraph", "program"];
const CANDIDATES = 12;
/** Below this many files of code, two services would cost more than they save. */
const SMALL = 12;

const plural = (n: number, one: string, many = one + "s") =>
  `${n} ${n === 1 ? one : many}`;

/** Which parts of the system could become services, and in what order. */
export default function Modernize({
  repo,
  graph,
  id,
  pick,
  tell,
}: {
  repo: string;
  graph: Atlas;
  id: string;
  pick: (node: Node) => void;
  /** Lets the city show the area. */
  tell: (story: Story) => void;
}) {
  const lookup = React.useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  // Only areas holding real code can be moved; the largest come first.
  const domains = React.useMemo(() => {
    const members = new Map<string, number>();
    for (const n of graph.nodes)
      if (CODE.includes(n.kind) && n.domain_id && n.layer !== "test")
        members.set(n.domain_id, (members.get(n.domain_id) ?? 0) + 1);
    return [...members]
      .sort((a, b) => b[1] - a[1])
      .slice(0, CANDIDATES)
      .map(([key, size]) => ({ node: lookup.get(key)!, size }))
      .filter((d) => d.node);
  }, [graph, lookup]);

  const files = React.useMemo(
    () =>
      new Set(
        graph.nodes
          .filter((n) => n.path && CODE.includes(n.kind) && n.layer !== "test")
          .map((n) => n.path),
      ).size,
    [graph],
  );
  const [anyway, showAnyway] = React.useState(false);
  const small = files < SMALL && !anyway;

  const [plans, setPlans] = React.useState<Record<string, Plan>>({});
  const [chosen, choose] = React.useState("");
  const [contract, setContract] = React.useState<Contract>();
  const [error, fail] = React.useState("");
  React.useEffect(() => {
    let live = true;
    setPlans({});
    if (small) return;
    (async () => {
      for (const d of domains) {
        const r = await api.POST("/modernize/plan", {
          body: { repo, domain: d.node.id },
        });
        if (!live) return;
        if (r.data) setPlans((all) => ({ ...all, [d.node.id]: r.data! }));
      }
    })().catch((e) => live && fail(String(e)));
    return () => {
      live = false;
    };
  }, [repo, domains, small]);

  // Self-contained areas are the easiest to lift out.
  const independence = (p: Plan) =>
    p.internal + p.boundary
      ? Math.round((100 * p.internal) / (p.internal + p.boundary))
      : 0;
  const ranked = [...domains].sort(
    (a, b) =>
      (plans[b.node.id] ? independence(plans[b.node.id]) : -1) -
        (plans[a.node.id] ? independence(plans[a.node.id]) : -1) ||
      b.size - a.size,
  );
  const fromSelection = lookup.get(id)?.domain_id;
  const current =
    chosen ||
    (domains.some((d) => d.node.id === fromSelection)
      ? fromSelection!
      : (ranked[0]?.node.id ?? ""));
  React.useEffect(() => {
    if (current && !small) tell({ kind: "area", domain: current });
  }, [current, small]);
  const plan = plans[current];
  const area = lookup.get(current);

  const name = (key: string) => lookup.get(key)?.name ?? key;
  const chips = (keys: string[], empty: string) =>
    keys.length ? (
      <>
        {keys.slice(0, 16).map((key) => {
          const node = lookup.get(key);
          return (
            <button
              key={key}
              title={node?.qualname}
              onClick={() => node && pick(node)}
            >
              {name(key)}
            </button>
          );
        })}
        {keys.length > 16 && <small>+{keys.length - 16} more</small>}
      </>
    ) : (
      <p>{empty}</p>
    );

  function exportPlan() {
    if (!plan || !area) return;
    const list = (title: string, keys: string[]) =>
      `## ${title}\n\n` +
      (keys.length
        ? keys
            .map((k) => {
              const n = lookup.get(k);
              return `- ${n?.qualname ?? k}${n?.path ? ` (${n.path}:${n.start_line})` : ""}`;
            })
            .join("\n")
        : "- None") +
      "\n";
    const text = [
      `# Extraction plan: ${area.name}\n`,
      `${independence(plan)}% of its relationships stay inside it (${plan.internal} inside, ${plan.boundary} crossing).\n`,
      list("Interfaces to expose", plan.seams),
      list("Shared data to separate", plan.shared),
      list("Consider moving with it", plan.suggested),
      ...plan.waves.map((wave, i) =>
        list(`Wave ${i + 1} (${plan.levels[i].toLowerCase()} risk)`, wave),
      ),
    ].join("\n");
    download(new Blob([text]), `modernize-${area.name}.md`);
  }

  const copybooks = graph.nodes.filter((n) => n.kind === "copybook");

  return (
    <div className="modern">
      {small && domains.length > 0 ? (
        <section className="modern-small">
          <h2>Leave this in one piece</h2>
          <p>
            This project has {plural(files, "file")} of code. At this size
            separate services would add work and save little: more to deploy,
            more to watch, and calls that can fail on the way.
          </p>
          {domains.length > 1 && (
            <button onClick={() => showAnyway(true)}>
              Show how its parts depend on each other
            </button>
          )}
        </section>
      ) : (
        <p className="modern-lead">
          {files < SMALL
            ? "How self-contained each part is. This project is small enough to stay in one piece."
            : "Which part could become its own service? Areas are ranked by how much of their work stays inside them."}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {!domains.length && <p>This project has no code areas to separate.</p>}
      <div
        className="modern-candidates"
        role="group"
        aria-label="Candidates"
        hidden={small}
      >
        {ranked.map(({ node, size }) => {
          const p = plans[node.id];
          return (
            <button
              key={node.id}
              aria-pressed={node.id === current}
              onClick={() => choose(node.id)}
            >
              <b>{node.name}</b>
              <span className="modern-meter">
                <i style={{ width: (p ? independence(p) : 0) + "%" }} />
              </span>
              <small>
                {p ? `${independence(p)}% self-contained` : "Measuring…"} ·{" "}
                {plural(size, "routine")}
              </small>
            </button>
          );
        })}
      </div>
      {plan && area && (
        <>
          <div className="modern-head">
            <h2>Extracting {area.name}</h2>
            <button onClick={exportPlan}>Export the plan</button>
          </div>
          <div className="modern-boundary">
            <section aria-label="Interfaces to expose">
              <h3>1 · Interfaces to expose</h3>
              <p>Called from outside, so they become the service’s API.</p>
              {chips(plan.seams, "Nothing outside calls into it.")}
            </section>
            <section aria-label="Shared data">
              <h3>2 · Data to separate</h3>
              <p>Also used elsewhere. Decide who owns it.</p>
              {chips(plan.shared, "It shares no data with the rest.")}
            </section>
            <section aria-label="Move together">
              <h3>3 · Move together</h3>
              <p>Outside code so tied to it that splitting them costs more.</p>
              {chips(plan.suggested, "Nothing else needs to come along.")}
            </section>
          </div>
          <h3 className="modern-sub">Migration order</h3>
          <p>
            Each wave depends only on the waves before it, so it can be moved
            and tested on its own.
          </p>
          <ol className="modern-waves">
            {plan.waves.map((wave, i) => (
              <li key={i}>
                <header>
                  <b>Wave {i + 1}</b>
                  <small
                    className={plan.levels[i] === "High" ? "high" : ""}
                    title="Highest impact of changing anything in this wave"
                  >
                    {plan.levels[i]} risk
                  </small>
                </header>
                {chips(wave, "")}
              </li>
            ))}
          </ol>
        </>
      )}
      {copybooks.length > 0 && (
        <>
          <h3 className="modern-sub">Turn a copybook into a data contract</h3>
          <p>A JSON Schema and a Python dataclass from the COBOL layout.</p>
          <select
            aria-label="Copybook"
            defaultValue=""
            onChange={async (e) => {
              if (!e.target.value) return setContract(undefined);
              const r = await api.GET("/contracts/copybook/{key}", {
                params: { path: { key: e.target.value }, query: { repo } },
              });
              setContract(r.data);
            }}
          >
            <option value="">Choose a copybook</option>
            {copybooks.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name}
              </option>
            ))}
          </select>
          {contract && (
            <div className="modern-contract">
              <pre>{contract.dataclass}</pre>
              <pre>{JSON.stringify(contract.json_schema, null, 2)}</pre>
            </div>
          )}
        </>
      )}
    </div>
  );
}
