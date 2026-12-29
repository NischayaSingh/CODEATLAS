import React, { useEffect, useMemo, useState } from "react";
import type { Atlas, Node } from "../../lib/client";
import "./compare.css";

const statuses = ["added", "changed", "removed"] as const;
type Status = (typeof statuses)[number];
type Change = {
  id: string;
  kind: "node" | "edge";
  status: Status;
  domain: string;
  label: string;
  path: string;
  risk: number;
  level?: string;
  affected: number;
};
type Comparison = { base: string; head: string; changes: Change[] };
type Commit = { sha: string; message: string; author: string; date: string };
type Refs = { branches: string[]; commits: Commit[] };

// Containers change whenever anything inside them does, so they only repeat it.
const CONTAINERS = /^(domain|file|package|module):/;
const VERBS: Record<string, string> = {
  CALLS: "calls",
  IMPORTS: "imports",
  READS: "reads",
  WRITES: "writes",
  ROUTES_TO: "is handled by",
  INSTANTIATES: "creates",
  INHERITS: "extends",
  PERFORMS: "performs",
  COPIES: "includes",
  MAPS_TO: "is stored in",
};

async function read<T>(
  path: string,
  params: Record<string, string>,
  signal: AbortSignal,
): Promise<T> {
  const response = await fetch(
    "/api/git/compare" + path + "?" + new URLSearchParams(params),
    { signal },
  );
  if (!response.ok)
    throw Error((await response.json()).detail || "Comparison unavailable");
  return response.json();
}

const short = (label: string) => label.split(".").slice(-2).join(".");

/** An edge label reads "a → b (CALLS)"; say it as a sentence. */
function sentence(label: string) {
  const parts = label.match(/^(.*) → (.*) \((\w+)\)$/);
  if (!parts) return label;
  const verb = VERBS[parts[3]] ?? parts[3].toLowerCase().replaceAll("_", " ");
  return `${short(parts[1])} ${verb} ${short(parts[2])}`;
}

export default function Compare({
  repo,
  graph,
  pick,
}: {
  repo: string;
  graph?: Atlas;
  pick: (node: Node) => void;
}) {
  const [refs, setRefs] = useState<Refs>({ branches: [], commits: [] });
  const [base, setBase] = useState(""),
    [head, setHead] = useState("");
  const [result, setResult] = useState<Comparison>();
  const [message, setMessage] = useState("Reading Git history…");
  const [filter, setFilter] = useState<Status | "">("");
  // The first comparison may widen itself if the last commit changed nothing.
  const [automatic, setAutomatic] = useState(true);
  const commits = refs.commits;

  useEffect(() => {
    if (!repo) return;
    const controller = new AbortController();
    read<Refs>("/refs", { repo }, controller.signal)
      .then((data) => {
        setRefs(data);
        const last = data.commits.length - 1;
        if (last < 1)
          return setMessage("Two commits are needed to compare versions.");
        setBase(data.commits[last - 1].sha);
        setHead(data.commits[last].sha);
      })
      .catch((e) => !controller.signal.aborted && setMessage(e.message));
    return () => controller.abort();
  }, [repo]);

  useEffect(() => {
    if (!base || !head) return;
    const controller = new AbortController();
    setMessage("Indexing both versions and comparing…");
    read<Comparison>("", { repo, base, head }, controller.signal)
      .then((data) => {
        if (
          automatic &&
          !data.changes.length &&
          commits.length > 2 &&
          base !== commits[0].sha
        )
          return setBase(commits[0].sha);
        setResult(data);
        setMessage("");
      })
      .catch((e) => !controller.signal.aborted && setMessage(e.message));
    return () => controller.abort();
  }, [repo, base, head]);

  const lookup = useMemo(
    () => new Map(graph?.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const summary = useMemo(() => {
    const changes = result?.changes ?? [];
    const symbols = changes.filter(
      (c) => c.kind === "node" && !CONTAINERS.test(c.id),
    );
    const links = changes.filter(
      (c) =>
        c.kind === "edge" && !/→ .*\((CONTAINS|CO_CHANGES)\)$/.test(c.label),
    );
    const shown = [...symbols, ...links].filter(
      (c) => !filter || c.status === filter,
    );
    const files = new Map<string, Change[]>();
    for (const c of shown) {
      const key = c.path || "Outside the project";
      files.set(key, [...(files.get(key) ?? []), c]);
    }
    return {
      symbols,
      links,
      files: [...files].sort(
        (a, b) =>
          Math.max(...b[1].map((c) => c.risk)) -
            Math.max(...a[1].map((c) => c.risk)) || a[0].localeCompare(b[0]),
      ),
      riskiest: [...symbols].sort((a, b) => b.risk - a.risk)[0],
    };
  }, [result, filter]);
  const count = (list: Change[], status: Status) =>
    list.filter((c) => c.status === status).length;

  function choose(from: string, to: string) {
    setAutomatic(false);
    setResult(undefined);
    setBase(from);
    setHead(to);
  }
  const option = (c: Commit) => (
    <option key={c.sha} value={c.sha}>
      {c.date.slice(0, 10)} · {c.sha.slice(0, 7)} · {c.message.slice(0, 60)}
    </option>
  );
  const last = commits.length - 1;

  return (
    <div className="compare">
      {last >= 1 && (
        <div className="compare-bar">
          <label>
            From
            <select value={base} onChange={(e) => choose(e.target.value, head)}>
              {[...commits].reverse().map(option)}
            </select>
          </label>
          <label>
            To
            <select value={head} onChange={(e) => choose(base, e.target.value)}>
              {[...commits].reverse().map(option)}
            </select>
          </label>
          <div className="segmented" role="group" aria-label="Quick ranges">
            {[
              ["Last commit", 1],
              ["Last 5", 5],
              ["All history", last],
            ].map(([title, back]) => (
              <button
                key={title}
                onClick={() =>
                  choose(
                    commits[Math.max(0, last - Number(back))].sha,
                    commits[last].sha,
                  )
                }
              >
                {title}
              </button>
            ))}
          </div>
        </div>
      )}
      {message && <p role="status">{message}</p>}
      {result && !message && (
        <>
          <p className="compare-story">
            {result.changes.length
              ? `${summary.symbols.length} symbols and ${summary.links.length} relationships differ between these two versions.`
              : "The two versions have the same code structure."}
            {summary.riskiest && summary.riskiest.risk > 0 && (
              <>
                {" "}
                The riskiest change is <b>{short(summary.riskiest.label)}</b>,
                which {summary.riskiest.affected} other symbols depend on.
              </>
            )}
          </p>
          <div className="compare-tiles">
            {statuses.map((status) => (
              <button
                key={status}
                className={status}
                aria-pressed={filter === status}
                onClick={() => setFilter(filter === status ? "" : status)}
              >
                <b>{count(summary.symbols, status)}</b>
                <span>symbols {status}</span>
                <small>{count(summary.links, status)} relationships</small>
              </button>
            ))}
          </div>
          <div className="compare-files">
            {summary.files.slice(0, 30).map(([path, changes]) => (
              <section key={path}>
                <h3>{path}</h3>
                {changes.slice(0, 14).map((c) => {
                  const node = c.kind === "node" ? lookup.get(c.id) : undefined;
                  const text =
                    c.kind === "node" ? short(c.label) : sentence(c.label);
                  return (
                    <div key={c.kind + c.id} className="compare-row">
                      <i className={c.status}>{c.status}</i>
                      {node ? (
                        <button onClick={() => pick(node)}>{text}</button>
                      ) : (
                        <span>{text}</span>
                      )}
                      {c.kind === "node" && c.risk > 0 && (
                        <small
                          title={`${c.affected} symbols depend on it`}
                          className={c.level === "High" ? "high" : ""}
                        >
                          {c.level ?? ""} risk
                        </small>
                      )}
                    </div>
                  );
                })}
                {changes.length > 14 && (
                  <small>{changes.length - 14} more in this file.</small>
                )}
              </section>
            ))}
            {summary.files.length > 30 && (
              <p>{summary.files.length - 30} further files are not listed.</p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
