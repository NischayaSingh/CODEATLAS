import React from "react";
import type { components } from "../api/schema";
import { api } from "../lib/client";
import { Icon } from "./Icons";

type Sample = components["schemas"]["SampleProject"];
type Job = components["schemas"]["Job"];
/** The one that the guided edits of AI Impact are made for. */
const GUIDED = "sample-shop";

/** Projects that come with CodeAtlas, from a small shop to a mainframe system. */
export function Samples({
  open,
  added,
}: {
  open: (repo: string, guided: boolean) => void;
  added: (job: Job, guided: boolean) => void;
}) {
  const [all, setAll] = React.useState<Sample[]>([]);
  const [adding, setAdding] = React.useState("");
  const [problem, setProblem] = React.useState("");
  React.useEffect(() => {
    api
      .GET("/samples")
      .then((r) => setAll(r.data ?? []))
      .catch(() => {});
  }, []);
  async function start(s: Sample) {
    if (s.repo) return open(s.repo, s.id === GUIDED);
    setAdding(s.id);
    setProblem("");
    try {
      const r = await api.POST("/repos/sample", {
        params: { query: { name: s.id } },
      });
      let job = r.data;
      if (!job)
        throw Error(`${s.title} could not be added (${r.response.status}).`);
      while (job.state !== "done" && job.state !== "failed") {
        await new Promise((r) => setTimeout(r, 300));
        const next: { data?: Job } = await api.GET("/jobs/{key}", {
          params: { path: { key: job.id } },
        });
        if (!next.data) throw Error("That was interrupted. Try again.");
        job = next.data;
      }
      if (job.state === "failed") throw Error(job.message);
      added(job, s.id === GUIDED);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    } finally {
      setAdding("");
    }
  }
  if (!all.length) return null;
  return (
    <section aria-labelledby="home-samples">
      <h2 id="home-samples">
        Sample projects <small>Open one to look around</small>
      </h2>
      <ul className="home-samples">
        {all.map((s) => (
          <li key={s.id}>
            <button disabled={!!adding} onClick={() => start(s)}>
              <small>{s.language}</small>
              <b>{s.title}</b>
              <span>{s.about}</span>
              <em>
                {adding === s.id ? (
                  <>
                    <i className="spinner" aria-hidden="true" /> Reading the
                    code…
                  </>
                ) : (
                  <>
                    {s.id === GUIDED ? "Try AI Impact on it" : "Open its city"}
                    <Icon name="send" size={14} />
                  </>
                )}
              </em>
            </button>
          </li>
        ))}
      </ul>
      {problem && (
        <p role="alert" className="home-problem">
          {problem}
        </p>
      )}
    </section>
  );
}
