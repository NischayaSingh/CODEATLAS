import React, { useState } from "react";
import { api, type Atlas } from "./client";
import type { components } from "./api/schema";
type Schemas = components["schemas"];
export default function Routing({
  graph,
  repo,
  id,
  view,
  pick,
  highlight,
}: {
  graph: Atlas;
  repo: string;
  id: string;
  view: string;
  pick: (id: string) => void;
  highlight: (ids: string[]) => void;
}) {
  const [from, start] = useState(id),
    [to, end] = useState(""),
    [base, setBase] = useState(""),
    [head, setHead] = useState(""),
    [diff, patch] = useState(""),
    [routes, setRoutes] = useState<Schemas["Route"][]>([]),
    [result, setResult] = useState<Schemas["Impact"]>(),
    [state, msg] = useState("");
  const name = (i: string) => graph.nodes.find((n) => n.id === i)?.name ?? i;
  async function run() {
    msg("Computing…");
    try {
      if (view === "Directions") {
        const r = await api.GET("/paths", {
          params: { query: { repo, from, to } },
        });
        if (!r.data) throw Error("Route request failed");
        setRoutes(r.data);
        highlight(r.data[0]?.nodes ?? []);
        msg(r.data.length ? "" : "No connecting route.");
      } else {
        const r = await api.POST("/impact", {
          body: {
            repo,
            ids: diff || base ? [] : [id],
            diff,
            base: base || null,
            head: head || null,
          },
        });
        if (!r.data) throw Error("Impact request failed");
        setResult(r.data);
        highlight([...r.data.changed, ...r.data.affected.map((n) => n.id)]);
        msg("");
      }
    } catch (e) {
      msg(String(e));
    }
  }
  const picker = (
    label: string,
    value: string,
    change: (v: string) => void,
  ) => (
    <label>
      {label}
      <select
        aria-label={label}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        <option value="">Select symbol</option>
        {graph.nodes.map((n) => (
          <option key={n.id} value={n.id}>
            {n.qualname}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="analysis">
      {view === "Directions" ? (
        <>
          {picker("From", from, start)}
          {picker("To", to, end)}
        </>
      ) : (
        <>
          <p>
            Simulate a change to {name(id) || "a selected symbol"}, or paste a
            unified diff.
          </p>
          <label>
            Base revision
            <input
              value={base}
              onChange={(e) => setBase(e.target.value)}
              placeholder="HEAD~1"
            />
          </label>
          <label>
            Head revision
            <input
              value={head}
              onChange={(e) => setHead(e.target.value)}
              placeholder="HEAD"
            />
          </label>
          <textarea
            aria-label="Unified diff"
            value={diff}
            onChange={(e) => patch(e.target.value)}
          />
        </>
      )}
      <button
        disabled={
          view === "Directions"
            ? !(from && to)
            : !(id || diff || (base && head)) || !!base !== !!head
        }
        onClick={run}
      >
        {view === "Directions" ? "Find routes" : "Simulate road closure"}
      </button>
      <p>{state}</p>
      {view === "Directions"
        ? routes.map((r, i) => (
            <article key={i}>
              <button onClick={() => highlight(r.nodes)}>
                Route {i + 1} ·{" "}
                {r.directed ? "directed" : "includes reverse travel"}
              </button>
              <ol>
                {r.nodes.map((n, j) => (
                  <li key={n}>
                    <button onClick={() => pick(n)}>{name(n)}</button>{" "}
                    {j > 0 &&
                      r.steps[j - 1].kind +
                        " · L" +
                        r.steps[j - 1].evidence[0]?.line}
                  </li>
                ))}
              </ol>
            </article>
          ))
        : result && (
            <>
              <h2>Risk {result.risk}/100</h2>
              <p>
                {result.entries.length} entry points · {result.tests.length}{" "}
                test symbols · {result.tables.length} tables
              </p>
              {result.entries.map((i) => (
                <button key={i} onClick={() => pick(i)}>
                  ◆ {name(i)}
                </button>
              ))}
              {result.tables.map((i) => (
                <button key={i} onClick={() => pick(i)}>
                  ▤ {name(i)}
                </button>
              ))}
              {result.tests.map((i) => (
                <button key={i} onClick={() => pick(i)}>
                  Test · {name(i)}
                </button>
              ))}
              {result.affected.map((n) => (
                <div key={n.id}>
                  <button onClick={() => pick(n.id)}>{name(n.id)}</button>{" "}
                  {n.distance} hops · {Math.round(n.confidence * 100)}%
                  confidence
                </div>
              ))}
            </>
          )}
    </div>
  );
}
