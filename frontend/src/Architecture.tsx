import React from "react";
import type { Atlas, Node } from "./client";

export function RiskBadge({ node }: { node: Node }) {
  const m = node.metrics;
  if (!m) return null;
  const drivers = [
    {
      points: 35 * Math.min(m.complexity / 25, 1),
      reason: "The code has many decision paths.",
    },
    {
      points: 35 * Math.min(m.fan_in / 20, 1),
      reason: `${m.fan_in} ${m.fan_in === 1 ? "symbol depends" : "symbols depend"} on this node.`,
    },
    {
      points: 30 * Math.min(m.churn_90d / 500, 1),
      reason: `${m.churn_90d} lines changed in this file over 90 days.`,
    },
  ].sort((a, b) => b.points - a.points);
  const score = Math.round(
    drivers.reduce((v, d) => v + d.points, 0) *
      (1 - 0.25 * Math.min(m.test_refs / 4, 1)),
  );
  return (
    <div className="node-risk">
      <b>Risk {score}/100</b>
      <p>
        {score
          ? drivers[0].reason
          : "The indexed metrics show little change or dependency pressure."}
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
