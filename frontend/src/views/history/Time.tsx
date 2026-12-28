import React, { useState, useEffect } from "react";
import { api } from "../../lib/client";
import type { components } from "../../api/schema";
import "./time.css";
type Frame = components["schemas"]["Frame"];

const measures = [
  ["cross_domain", "Links across domains", (v: number) => v.toLocaleString()],
  [
    "cyclic_components",
    "Circular dependency groups",
    (v: number) => v.toLocaleString(),
  ],
  [
    "dead_ratio",
    "Possibly unused code",
    (v: number) => (v * 100).toFixed(1) + "%",
  ],
] as const;

export default function Time({ repo }: { repo: string }) {
  const [frames, setFrames] = useState<Frame[]>([]),
    [total, expect] = useState(0),
    [picked, pick] = useState<number>(),
    [play, playing] = useState(false),
    [status, msg] = useState("");
  useEffect(() => {
    let live = true;
    setFrames([]);
    expect(0);
    pick(undefined);
    playing(false);
    msg("Reading Git history…");
    if (!repo) return;
    (async () => {
      const r = await api.GET("/git/snapshots", {
        params: { query: { repo } },
      });
      if (!r.data)
        throw (
          (r.error as { detail?: string })?.detail ?? "No Git history found."
        );
      const commits = r.data;
      const all: Frame[] = [];
      expect(commits.length);
      for (const c of commits) {
        if (!live) return;
        const f = await api.GET("/git/snapshot/{sha}", {
          params: { path: { sha: c.sha }, query: { repo } },
        });
        if (!f.data) throw Error("A commit could not be read");
        all.push(f.data);
        setFrames([...all]);
      }
      if (live) msg(all.length ? "" : "This project has no Git history.");
    })().catch((e) => live && msg(String(e)));
    return () => {
      live = false;
    };
  }, [repo]);
  useEffect(() => {
    if (!play || !frames.length) return;
    const t = setInterval(
      () => pick((v) => ((v ?? frames.length - 1) + 1) % frames.length),
      900,
    );
    return () => clearInterval(t);
  }, [play, frames.length]);

  // The newest commit is shown until another is chosen.
  const i = picked ?? frames.length - 1;
  const frame = frames[i];
  const loading = total > frames.length;
  if (!frame || loading)
    return (
      <div className="analysis history">
        <p>
          {loading
            ? `Reading commit ${frames.length + 1} of ${total}…`
            : status}
        </p>
      </div>
    );
  const before = new Set(frames[i - 1]?.files ?? []);
  const now = new Set(frame.files);
  const added = i ? frame.files.filter((f) => !before.has(f)) : [];
  const removed = [...before].filter((f) => !now.has(f));
  return (
    <div className="analysis history">
      <ol className="history-list" aria-label="Commits, newest first">
        {frames
          .map((f, n) => (
            <li key={f.commit.sha}>
              <button
                aria-current={n === i}
                onClick={() => {
                  playing(false);
                  pick(n);
                }}
              >
                <b>{f.commit.message}</b>
                <small>
                  {f.commit.date.slice(0, 10)} · {f.commit.author} ·{" "}
                  {f.commit.sha.slice(0, 7)}
                </small>
              </button>
            </li>
          ))
          .reverse()}
      </ol>
      <div className="history-detail">
        <h2>{frame.commit.message}</h2>
        {frame.about && (
          <p className="history-note">
            {frame.about}{" "}
            {frame.link && (
              <a href={frame.link} target="_blank" rel="noreferrer">
                {frame.link.replace("https://", "")}
              </a>
            )}
          </p>
        )}
        {frames.length > 1 ? (
          <div className="history-scrub">
            <button onClick={() => playing(!play)}>
              {play ? "Pause" : "Play"}
            </button>
            <input
              aria-label="Commit"
              type="range"
              min="0"
              max={frames.length - 1}
              value={i}
              onChange={(e) => {
                playing(false);
                pick(+e.target.value);
              }}
            />
            <span>
              {i + 1} of {frames.length}
            </span>
          </div>
        ) : frame.about ? null : (
          <p className="history-note">
            Only one commit has touched this project, so there is no earlier
            state to compare with yet.
          </p>
        )}
        <div className="history-measures">
          {measures.map(([key, label, show]) => {
            const values = frames.map((f) => f.drift[key] ?? 0);
            const top = Math.max(...values) || 1;
            const x = (n: number) => (n * 200) / (values.length - 1);
            const y = (v: number) => 34 - (30 * v) / top;
            return (
              <article key={key}>
                <span>{label}</span>
                <b>{show(values[i])}</b>
                {values.length > 1 && (
                  <svg
                    viewBox="-4 0 208 38"
                    aria-label={label + " over time"}
                    role="img"
                  >
                    <polyline
                      fill="none"
                      stroke="var(--accent)"
                      strokeWidth="2"
                      points={values.map((v, n) => x(n) + "," + y(v)).join(" ")}
                    />
                    <circle
                      cx={x(i)}
                      cy={y(values[i])}
                      r="3.5"
                      fill="var(--accent)"
                    />
                  </svg>
                )}
              </article>
            );
          })}
        </div>
        <h3>
          {frame.files.length} {frame.files.length === 1 ? "file" : "files"}
          {i > 0 && ` · ${added.length} added · ${removed.length} removed`}
        </h3>
        <ul className="history-files">
          {added.map((f) => (
            <li key={f} className="added">
              + {f}
            </li>
          ))}
          {removed.map((f) => (
            <li key={f} className="removed">
              − {f}
            </li>
          ))}
          {frame.files
            .filter((f) => !added.includes(f))
            .map((f) => (
              <li key={f}>{f}</li>
            ))}
        </ul>
      </div>
    </div>
  );
}
