import React, { useState, useEffect } from "react";
import { api } from "./client";
import type { components } from "./api/schema";
type Frame = components["schemas"]["Frame"];
export default function Time({ repo }: { repo: string }) {
  const [frames, setFrames] = useState<Frame[]>([]),
    [i, move] = useState(0),
    [play, playing] = useState(false),
    [status, msg] = useState("");
  useEffect(() => {
    let live = true;
    setFrames([]);
    move(0);
    msg("Reading Git history…");
    (async () => {
      const r = await api.GET("/git/snapshots", {
        params: { query: { repo } },
      });
      const all: Frame[] = [];
      for (const c of r.data ?? []) {
        if (!live) return;
        const f = await api.GET("/git/snapshot/{sha}", {
          params: { path: { sha: c.sha }, query: { repo } },
        });
        if (!f.data) throw Error("Snapshot unavailable");
        all.push(f.data);
      }
      if (live) {
        setFrames(all);
        msg(all.length ? "" : "No Git history available.");
      }
    })().catch((e) => live && msg(String(e)));
    return () => {
      live = false;
    };
  }, [repo]);
  useEffect(() => {
    if (!play || !frames.length) return;
    const t = setInterval(() => move((v) => (v + 1) % frames.length), 800);
    return () => clearInterval(t);
  }, [play, frames.length]);
  const f = frames[i],
    union = [...new Set(frames.flatMap((x) => x.files))].sort();
  return (
    <div className="analysis">
      {status ||
        (f && (
          <>
            <p>
              {f.commit.date.slice(0, 10)} · {f.commit.author} ·{" "}
              {f.commit.sha.slice(0, 8)}
            </p>
            <h2>{f.commit.message}</h2>
            <button onClick={() => playing(!play)}>
              {play ? "Pause" : "Play"}
            </button>
            <input
              aria-label="Commit"
              type="range"
              min="0"
              max={frames.length - 1}
              value={i}
              onChange={(e) => move(+e.target.value)}
            />
            <p>
              {i + 1} / {frames.length} commits　·　{f.files.length} files
            </p>
            <div className="timelinegrid">
              {union.map((p) => (
                <code
                  key={p}
                  className={f.files.includes(p) ? undefined : "absent"}
                >
                  {p}
                </code>
              ))}
            </div>
            <h3>Architecture drift</h3>
            {Object.keys(f.drift).map((k) => (
              <div key={k}>
                <span title={k === "dead_ratio" ? "Dead code" : undefined}>
                  {k === "dead_ratio" ? "Unused code" : k.replaceAll("_", " ")}
                </span>{" "}
                · {f.drift[k].toFixed(2)}
                <svg viewBox="0 0 300 40" aria-label={k}>
                  <polyline
                    fill="none"
                    stroke="var(--accent)"
                    strokeWidth="2"
                    points={frames
                      .map(
                        (v, j) =>
                          (j * 300) / Math.max(1, frames.length - 1) +
                          "," +
                          (38 -
                            (34 * v.drift[k]) /
                              Math.max(1, ...frames.map((x) => x.drift[k]))),
                      )
                      .join(" ")}
                  />
                </svg>
              </div>
            ))}
          </>
        ))}
    </div>
  );
}
