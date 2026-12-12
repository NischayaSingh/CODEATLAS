import React, { useState, useEffect } from "react";
import { api } from "../../lib/client";
import type { components } from "../../api/schema";
type Step = components["schemas"]["Message"];
export default function Sequence({
  repo,
  id,
  depth,
  noise,
  onSelect,
  onLine,
}: {
  repo: string;
  id: string;
  depth: number;
  noise: boolean;
  onSelect: (id: string) => void;
  onLine: (line: number) => void;
}) {
  const [steps, load] = useState<Step[]>([]),
    [status, msg] = useState("");
  useEffect(() => {
    let live = true;
    load([]);
    msg("Following calls…");
    api
      .GET("/flow/exec/{key}", {
        params: {
          path: { key: id },
          query: { repo, depth, hide_noise: noise },
        },
      })
      .then((r) => {
        if (!live) return;
        load(r.data ?? []);
        msg(r.data?.length ? "" : "No execution steps for this symbol.");
      })
      .catch((e) => live && msg(String(e)));
    return () => {
      live = false;
    };
  }, [repo, id, depth, noise]);
  const lanes = [
    "api",
    "service",
    "domain",
    "data",
    "external",
    "util",
    "test",
  ].filter((l) =>
    steps.some((s) => s.source_layer === l || s.target_layer === l),
  );
  const name = (id: string) => id.split("#").pop()?.split(".").pop();
  return (
    <div className="sequence">
      {status}
      <div style={{ minWidth: lanes.length * 155 }}>
        <div
          className="lanes"
          style={{
            gridTemplateColumns:
              "repeat(" + Math.max(1, lanes.length) + ",1fr)",
          }}
        >
          {lanes.map((l) => (
            <b key={l}>{l.toUpperCase()}</b>
          ))}
        </div>
        {steps.map((s, i) => {
          const a = lanes.indexOf(s.source_layer),
            b = lanes.indexOf(s.target_layer);
          return (
            <div
              key={i}
              className="lanes"
              style={{
                gridTemplateColumns: "repeat(" + lanes.length + ",1fr)",
              }}
            >
              <button
                style={{
                  gridColumn: Math.min(a, b) + 1 + " / " + (Math.max(a, b) + 2),
                }}
                onClick={() => {
                  onSelect(s.source);
                  onLine(s.line);
                }}
              >
                <small>
                  {s.fragment} {s.label} · L{s.line}{" "}
                  {s.confidence < 0.7 ? " · unresolved" : ""}
                </small>
                <br />
                {name(s.source)} → {name(s.target)} {s.cycle ? "↻ cycle" : ""}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
