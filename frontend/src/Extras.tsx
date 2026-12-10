import React, { useState, useEffect } from "react";
import { api, type Atlas } from "./client";
import type { components } from "./api/schema";
type Schema = components["schemas"];
function download(blob: Blob, name: string) {
  const u = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
export function ExportMenu({ repo, level }: { repo: string; level: number }) {
  const [fmt, format] = useState("html"),
    [error, fail] = useState("");
  async function save() {
    try {
      fail("");
      if (fmt === "png") {
        const { toPng } = await import("html-to-image");
        const section = document.querySelector("main section") as HTMLElement;
        const url = await toPng(section, { backgroundColor: "#152022" });
        download(await (await fetch(url)).blob(), "codeatlas.png");
        return;
      }
      const r = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo, level, format: fmt }),
      });
      if (!r.ok) throw Error("Export failed");
      download(
        await r.blob(),
        "codeatlas." + (fmt === "mermaid" ? "mmd" : fmt),
      );
    } catch (e) {
      fail(String(e));
    }
  }
  return (
    <div className="export">
      <select
        aria-label="Export format"
        value={fmt}
        onChange={(e) => format(e.target.value)}
      >
        {["html", "svg", "png", "mermaid", "json", "md"].map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
      <button disabled={!repo} onClick={save}>
        Export
      </button>
      {error}
    </div>
  );
}
export function Tour({
  repo,
  onStep,
}: {
  repo: string;
  onStep: (s: string) => void;
}) {
  const [steps, load] = useState<Record<string, string>[]>([]),
    [i, move] = useState(-1),
    [auto, play] = useState(false),
    [note, edit] = useState("");
  const go = (j: number) => {
    if (j < 0 || j >= steps.length) {
      play(false);
      return;
    }
    move(j);
    edit(steps[j].note);
    onStep(steps[j].id);
  };
  useEffect(() => {
    if (!auto) return;
    const t = setTimeout(() => go(i + 1), 3000);
    return () => clearTimeout(t);
  }, [auto, i]);
  return (
    <div>
      <h3>Guided tour</h3>
      <button
        onClick={async () => {
          const { data } = await api.GET("/tours", {
            params: { query: { repo } },
          });
          load(data ?? []);
          if (data?.length) {
            move(0);
            edit(data[0].note);
            onStep(data[0].id);
          }
        }}
      >
        Generate onboarding tour
      </button>
      {i >= 0 && (
        <>
          <textarea
            aria-label="Tour note"
            value={note}
            onChange={(e) => {
              edit(e.target.value);
              load((v) =>
                v.map((s, j) => (j === i ? { ...s, note: e.target.value } : s)),
              );
            }}
          />
          <button onClick={() => go(i - 1)}>Prev</button>
          <button onClick={() => go(i + 1)}>Next</button>
          <button onClick={() => play(!auto)}>{auto ? "Pause" : "Play"}</button>
        </>
      )}
    </div>
  );
}
export function Modernize({
  repo,
  graph,
  id,
  pick,
}: {
  repo: string;
  graph: Atlas;
  id: string;
  pick: (s: string) => void;
}) {
  const domains = graph.nodes.filter((n) => n.kind === "domain"),
    sel = graph.nodes.find((n) => n.id === id);
  const [domain, choose] = useState(sel?.domain_id || domains[0]?.id || ""),
    [plan, show] = useState<Schema["Plan"]>(),
    [contract, setContract] = useState<Schema["Contract"]>(),
    [error, fail] = useState("");
  const name = (i: string) =>
    graph.nodes.find((n) => n.id === i)?.qualname ?? i;
  useEffect(() => {
    let live = true;
    show(undefined);
    if (domain)
      api
        .POST("/modernize/plan", { body: { repo, domain } })
        .then((r) => {
          if (live) show(r.data);
        })
        .catch((e) => live && fail(String(e)));
    return () => {
      live = false;
    };
  }, [domain, repo]);
  const list = (items: string[]) =>
    items.length
      ? items.map((i) => (
          <button key={i} onClick={() => pick(i)}>
            {name(i)}
          </button>
        ))
      : "None identified";
  return (
    <div className="analysis">
      <label>
        Candidate service{" "}
        <select value={domain} onChange={(e) => choose(e.target.value)}>
          {domains.map((n) => (
            <option key={n.id} value={n.id}>
              {n.qualname}
            </option>
          ))}
        </select>
      </label>
      {error}
      {plan && (
        <>
          <p>
            {plan.internal} internal relationships · {plan.boundary} boundary
            relationships
          </p>
          <h3>Seam interfaces</h3>
          {list(plan.seams)}
          <h3>Shared data</h3>
          {list(plan.shared)}
          <h3>Boundary adjustments</h3>
          {list(plan.suggested)}
          <h3>Migration waves</h3>
          {plan.waves.map((wave, i) => (
            <details key={i}>
              <summary>
                Wave {i + 1} · risk {plan.risk[i]}/100
              </summary>
              {list(wave)}
            </details>
          ))}
          <button
            onClick={() =>
              download(
                new Blob([
                  "# Extraction plan\n\n" +
                    name(domain) +
                    "\n\n" +
                    plan.waves
                      .map(
                        (wave, i) =>
                          "## Wave " +
                          (i + 1) +
                          " · risk " +
                          plan.risk[i] +
                          "/100\n" +
                          wave.map((v) => "- " + name(v)).join("\n"),
                      )
                      .join("\n\n"),
                ]),
                "modernization.md",
              )
            }
          >
            Export migration plan
          </button>
        </>
      )}
      <h3>Copybook contract</h3>
      <select
        aria-label="Copybook"
        defaultValue=""
        onChange={async (e) => {
          const r = await api.GET("/contracts/copybook/{key}", {
            params: { path: { key: e.target.value }, query: { repo } },
          });
          setContract(r.data);
        }}
      >
        <option value="">Choose copybook</option>
        {graph.nodes
          .filter((n) => n.kind === "copybook")
          .map((n) => (
            <option key={n.id} value={n.id}>
              {n.name}
            </option>
          ))}
      </select>
      {contract && <pre>{JSON.stringify(contract, null, 2)}</pre>}
    </div>
  );
}
