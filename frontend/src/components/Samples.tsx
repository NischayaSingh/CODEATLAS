import React from "react";
import type { components } from "../api/schema";
import { api } from "../lib/client";
import { SITUATIONS, type Place } from "../lib/place";
import { Icon } from "./Icons";

type Sample = components["schemas"]["SampleProject"];
type Job = components["schemas"]["Job"];
/** The one that the guided edits of AI Impact are made for. */
export const GUIDED = "sample-shop";
export const AI_IMPACT: Place = { view: "AI Impact" };
const CITY: Place = { view: "City" };

/** The projects that come with CodeAtlas, and opening one. A sample that is not here
 *  yet is added first. */
export function useSamples({
  open,
  added,
}: {
  open: (repo: string, place?: Place) => void;
  added: (job: Job, place: Place) => void;
}) {
  const [all, setAll] = React.useState<Sample[]>([]);
  /** The card that is being opened. */
  const [adding, setAdding] = React.useState("");
  const [problem, setProblem] = React.useState({ card: "", text: "" });
  React.useEffect(() => {
    api
      .GET("/samples")
      .then((r) => setAll(r.data ?? []))
      .catch(() => {});
  }, []);
  async function start(id: string, card: string, place: Place) {
    const s = all.find((s) => s.id === id);
    if (!s) return;
    if (s.repo) return open(s.repo, place);
    setAdding(card);
    setProblem({ card: "", text: "" });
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
      added(job, place);
    } catch (e) {
      setProblem({ card, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setAdding("");
    }
  }
  return { all, adding, problem, start };
}
type Shelf = ReturnType<typeof useSamples>;

const Go = ({ busy, says }: { busy: boolean; says: string }) => (
  <em>
    {busy ? (
      <>
        <i className="spinner" aria-hidden="true" /> Reading the code…
      </>
    ) : (
      <>
        {says}
        <Icon name="send" size={14} />
      </>
    )}
  </em>
);

/** Who CodeAtlas is for, shown on code that is already here. */
export function Situations({ shelf }: { shelf: Shelf }) {
  const { all, adding, problem, start } = shelf;
  return (
    <section aria-labelledby="home-situations">
      <h2 id="home-situations">
        Use cases <small>Each one opens on an example you can try</small>
      </h2>
      <ul className="home-samples home-situations">
        {SITUATIONS.map((s) => (
          <li key={s.title}>
            <button
              disabled={!!adding || !all.some((x) => x.id === s.sample)}
              onClick={() => start(s.sample, s.title, s.place)}
            >
              <small>{s.who}</small>
              <b>{s.title}</b>
              <span>{s.text}</span>
              <Go busy={adding === s.title} says={s.action} />
            </button>
          </li>
        ))}
      </ul>
      {SITUATIONS.some((s) => s.title === problem.card) && (
        <p role="alert" className="home-problem">
          {problem.text}
        </p>
      )}
    </section>
  );
}

/** Projects that come with CodeAtlas, from a small shop to a mainframe system. */
export function Samples({ shelf }: { shelf: Shelf }) {
  const { all, adding, problem, start } = shelf;
  if (!all.length) return null;
  return (
    <section aria-labelledby="home-samples">
      <h2 id="home-samples">
        Sample projects <small>Open one to look around</small>
      </h2>
      <ul className="home-samples">
        {all.map((s) => (
          <li key={s.id}>
            <button
              disabled={!!adding}
              onClick={() =>
                start(s.id, s.id, s.id === GUIDED ? AI_IMPACT : CITY)
              }
            >
              <small>{s.language}</small>
              <b>{s.title}</b>
              <span>{s.about}</span>
              <Go
                busy={adding === s.id}
                says={s.id === GUIDED ? "Try AI Impact on it" : "Open its city"}
              />
            </button>
          </li>
        ))}
      </ul>
      {all.some((s) => s.id === problem.card) && (
        <p role="alert" className="home-problem">
          {problem.text}
        </p>
      )}
    </section>
  );
}
