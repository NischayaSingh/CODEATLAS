import React from "react";
import { api, type Atlas, type Node } from "../../lib/client";

export function RiskBadge({ repo, node }: { repo: string; node: Node }) {
  const [report, setReport] = React.useState<{
    id: string;
    risk: number;
    affected: number;
    entries: number;
    tests: number;
  }>();
  const [failed, setFailed] = React.useState(false);
  React.useEffect(() => {
    let live = true;
    setFailed(false);
    api
      .POST("/impact", { body: { repo, ids: [node.id], diff: "" } })
      .then(({ data }) => {
        if (!live) return;
        if (!data) return setFailed(true);
        setReport({
          id: node.id,
          risk: data.risk,
          affected: data.affected.length,
          entries: data.entries.length,
          tests: data.tests.length,
        });
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [repo, node.id]);
  if (failed) return <p>The change risk could not be worked out.</p>;
  if (report?.id !== node.id) return <p>Working out what depends on this…</p>;
  const { risk, affected, entries, tests } = report;
  return (
    <div className="node-risk">
      <b>Change risk {risk}/100</b>
      <p>
        {affected
          ? `${affected} ${affected === 1 ? "symbol depends" : "symbols depend"} on it` +
            (entries
              ? `, reaching ${entries} entry ${entries === 1 ? "point" : "points"}`
              : "") +
            (tests ? "." : ". No test reaches it.")
          : "Nothing in this code depends on it."}
      </p>
    </div>
  );
}

export function Architecture({
  repo,
  graph,
  fly,
}: {
  repo: string;
  graph: Atlas;
  fly: (n: Node) => void;
}) {
  const [cycles, setCycles] = React.useState<string[][]>();
  const [failed, setFailed] = React.useState(false);
  React.useEffect(() => {
    const controller = new AbortController();
    setCycles(undefined);
    setFailed(false);
    fetch("/api/repos/" + encodeURIComponent(repo) + "/dependency-cycles", {
      signal: controller.signal,
    })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((rows) => {
        if (!controller.signal.aborted) setCycles(rows);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [repo, graph]);
  const stats = React.useMemo(() => {
    const nodes = graph.nodes;
    const symbols = nodes.filter(
      (n) =>
        !["domain", "package", "file", "module"].includes(n.kind) &&
        !n.is_external,
    );
    const complexity = new Map<string, number>();
    for (const n of symbols)
      complexity.set(
        n.path,
        Math.max(complexity.get(n.path) ?? 0, n.metrics?.complexity ?? 0),
      );
    const files = nodes
      .filter((n) => n.kind === "file")
      .map((n) => ({
        n,
        // Without recent history, complexity alone still ranks the files.
        score:
          Math.max(1, n.metrics?.churn_90d ?? 0) *
          Math.max(complexity.get(n.path) ?? 0, n.metrics?.complexity ?? 0),
      }))
      .sort((a, b) => b.score - a.score || a.n.path.localeCompare(b.n.path))
      .slice(0, 5);
    return {
      domains: nodes.filter((n) => n.kind === "domain"),
      entries: nodes.filter((n) => n.is_entry_point),
      unused: symbols.filter((n) => n.is_dead),
      symbols,
      files,
      used: [...symbols]
        .sort((a, b) => (b.metrics?.fan_in ?? 0) - (a.metrics?.fan_in ?? 0))
        .slice(0, 5),
      byId: new Map(nodes.map((n) => [n.id, n])),
    };
  }, [graph]);
  const cycle = cycles?.[0]?.map((id) => stats.byId.get(id)).find(Boolean);
  const stat = (label: string, value: string | number, n?: Node) => (
    <button disabled={!n} onClick={() => n && fly(n)}>
      {label} <b>{value}</b>
    </button>
  );
  return (
    <details className="architecture-health">
      <summary>Architecture health</summary>
      <div className="health-counts">
        {stat("Domains", stats.domains.length, stats.domains[0])}
        {stat("Entry points", stats.entries.length, stats.entries[0])}
        {stat(
          "Dependency cycles",
          cycles?.length ?? (failed ? "Unavailable" : "…"),
          cycle,
        )}
        {stat(
          "Unused code",
          Math.round(
            (100 * stats.unused.length) / Math.max(1, stats.symbols.length),
          ) + "%",
          stats.unused[0],
        )}
      </div>
      <strong title="90-day file churn × highest symbol complexity">
        Risky files
      </strong>
      {stats.files.map(({ n, score }) => (
        <button key={n.id} onClick={() => fly(n)}>
          {n.path} <b>{score}</b>
        </button>
      ))}
      <strong>Most depended-on symbols</strong>
      {stats.used.map((n) => (
        <button key={n.id} onClick={() => fly(n)}>
          {n.qualname} <b>{n.metrics?.fan_in ?? 0}</b>
        </button>
      ))}
    </details>
  );
}
