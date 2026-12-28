import React from "react";
import SymbolPicker from "../../components/SymbolPicker";
import type { Atlas, Node } from "../../lib/client";

export type Change =
  | { kind: "code"; id: string }
  | { kind: "diff"; diff: string }
  | { kind: "git"; base: string; head: string };

const hosted = !!import.meta.env.VITE_HOSTED;
const WORKING = "working copy";
const CALLABLE = ["function", "method", "paragraph", "program"];
const TABS = [
  ["code", "A function"],
  ["diff", "A diff"],
  ["git", "Git versions"],
] as [Change["kind"], string][];

/** The most depended-on functions: good things to try a change on. */
export function hotspots(graph: Atlas) {
  const weight = (n: Node) =>
    (n.metrics?.fan_in ?? 0) * (1 + (n.metrics?.complexity ?? 0));
  return graph.nodes
    .filter(
      (n) =>
        CALLABLE.includes(n.kind) &&
        n.layer !== "test" &&
        !n.is_external &&
        (n.metrics?.fan_in ?? 0) > 0,
    )
    .sort((a, b) => weight(b) - weight(a) || a.id.localeCompare(b.id))
    .filter((n, i, all) => all.findIndex((o) => o.name === n.name) === i)
    .slice(0, 5);
}

type Commit = { sha: string; message: string; date: string };

function GitVersions({
  repo,
  busy,
  onCheck,
}: {
  repo: string;
  busy: boolean;
  onCheck: (change: Change) => void;
}) {
  const [refs, setRefs] = React.useState<{
    branches: string[];
    commits: Commit[];
  }>();
  const [problem, setProblem] = React.useState("");
  const [base, setBase] = React.useState("");
  // A hosted project comes from GitHub, so there are no files being worked on.
  const [head, setHead] = React.useState(hosted ? "" : WORKING);
  React.useEffect(() => {
    const controller = new AbortController();
    fetch("/api/git/compare/refs?" + new URLSearchParams({ repo }), {
      signal: controller.signal,
    })
      .then(async (r) => {
        const data = await r.json();
        if (!r.ok) throw Error(data.detail);
        if (!data.commits.length) throw Error("");
        setRefs(data);
        // Uncommitted work first: that is what is about to be sent.
        const newest = data.commits.length - 1;
        setBase(data.commits[hosted ? Math.max(0, newest - 5) : newest].sha);
        if (hosted) setHead(data.commits[newest].sha);
      })
      .catch(
        (e) =>
          !controller.signal.aborted &&
          setProblem(
            e.message ||
              "This project has no Git history. Pick a function or paste a diff instead.",
          ),
      );
    return () => controller.abort();
  }, [repo]);
  if (problem) return <p className="change-hint">{problem}</p>;
  if (!refs) return <p className="change-hint">Reading Git history…</p>;
  const options = (
    <>
      <optgroup label="Commits">
        {[...refs.commits].reverse().map((c, i) => (
          <option key={c.sha} value={c.sha}>
            {(i ? "" : "Latest: ") + c.message.slice(0, 60)} (
            {c.sha.slice(0, 7)})
          </option>
        ))}
      </optgroup>
      {refs.branches.length > 0 && (
        <optgroup label="Branches">
          {refs.branches.map((b) => (
            <option key={b}>{b}</option>
          ))}
        </optgroup>
      )}
    </>
  );
  return (
    <form
      className="change-git"
      onSubmit={(e) => {
        e.preventDefault();
        onCheck({ kind: "git", base, head });
      }}
    >
      <label>
        What changed since
        <select value={base} onChange={(e) => setBase(e.target.value)}>
          {options}
        </select>
      </label>
      <label>
        Up to
        <select value={head} onChange={(e) => setHead(e.target.value)}>
          {!hosted && (
            <option value={WORKING}>
              My files now, including uncommitted work
            </option>
          )}
          {options}
        </select>
      </label>
      <button className="primary" disabled={busy || base === head}>
        Check this change
      </button>
    </form>
  );
}

/** Where the change comes from: a function, a pasted diff or two Git versions. */
export default function ChangePicker({
  repo,
  graph,
  tab,
  setTab,
  target,
  selected,
  busy,
  onCheck,
  onEdit,
}: {
  /** Opens AI Impact, on this code or wherever it starts. */
  onEdit: (id: string) => void;
  repo: string;
  graph: Atlas;
  tab: Change["kind"];
  setTab: (tab: Change["kind"]) => void;
  /** The function now in the report, if it came from one. */
  target: string;
  /** What is selected elsewhere in the app, when it differs. */
  selected?: Node;
  busy: boolean;
  onCheck: (change: Change) => void;
}) {
  const [diff, setDiff] = React.useState("");
  const suggestions = React.useMemo(() => hotspots(graph), [graph]);
  const code = (id: string) => onCheck({ kind: "code", id });
  const files = new Set(diff.match(/^\+\+\+ .+$/gm)).size;
  return (
    <div className="change-picker" data-guide="change">
      <div className="change-tabs" role="group" aria-label="What is changing">
        <span>I am changing</span>
        <div className="segmented">
          {TABS.map(([key, label]) => (
            <button
              key={key}
              aria-pressed={tab === key}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <button className="edit-analyze" onClick={() => onEdit(target)}>
          Edit &amp; Analyze
        </button>
      </div>
      {tab === "code" && (
        <div className="change-code">
          <SymbolPicker
            label="Function, API or table to change"
            value={target}
            graph={graph}
            onPick={code}
          />
          {selected && (
            <button className="primary" onClick={() => code(selected.id)}>
              Check {selected.name}
            </button>
          )}
          <div className="change-tries">
            <span>Often used:</span>
            {suggestions.map((n) => (
              <button
                key={n.id}
                aria-pressed={target === n.id}
                onClick={() => code(n.id)}
              >
                {n.name}
              </button>
            ))}
          </div>
        </div>
      )}
      {tab === "diff" && (
        <form
          className="change-diff"
          onSubmit={(e) => {
            e.preventDefault();
            onCheck({ kind: "diff", diff });
          }}
        >
          <textarea
            aria-label="Paste a diff"
            placeholder={
              "Paste a diff here. In your project, run: git diff\nFor a GitHub pull request, add .diff to its address and copy the page."
            }
            spellCheck={false}
            rows={diff ? 5 : 3}
            value={diff}
            onChange={(e) => setDiff(e.target.value)}
            onPaste={(e) => {
              const pasted = e.clipboardData.getData("text");
              // A whole diff needs no further press.
              if (!diff && /^@@ /m.test(pasted)) {
                e.preventDefault();
                setDiff(pasted);
                onCheck({ kind: "diff", diff: pasted });
              }
            }}
          />
          <div>
            <button className="primary" disabled={busy || !diff.trim()}>
              Check this change
            </button>
            {diff && (
              <button type="button" onClick={() => setDiff("")}>
                Clear
              </button>
            )}
            {files > 0 && (
              <span className="change-hint">
                {files} {files === 1 ? "file" : "files"} in this diff
              </span>
            )}
          </div>
        </form>
      )}
      {tab === "git" && (
        <GitVersions key={repo} repo={repo} busy={busy} onCheck={onCheck} />
      )}
    </div>
  );
}
