import React from "react";
import type { components } from "../api/schema";
import { api, type Atlas } from "../lib/client";
import type { Gist } from "../lib/gist";
import { Icon } from "./Icons";
import "./tour.css";

type Stop = components["schemas"]["TourStop"] & { ideas?: Gist["ideas"] };

/** What the project is, before the places in it. These cards have no place. */
function opening(name: string, gist: Gist | null | undefined): Stop[] {
  if (!gist) return [];
  const cards: Stop[] = [
    {
      id: "",
      title: "What " + name + " is about",
      note: gist.about + " " + gist.shape,
    },
  ];
  if (gist.ideas?.length)
    cards.push({
      id: "",
      title: "The ideas you will meet",
      note: "These words come back everywhere in the code.",
      ideas: gist.ideas.slice(0, 4),
    });
  return cards;
}

/** Long enough to read the note, and to look at the map once. */
const readingTime = (stop: Stop) =>
  Math.max(
    6000,
    2500 +
      55 *
        [stop.title, stop.note, ...(stop.ideas ?? []).map((i) => i.text)].join()
          .length,
  );

/** A card that walks through a few places worth seeing first in a project. It lies on
 *  the map it talks about, and leaves the tabs and the code free. */
export function Tour({
  repo,
  name,
  gist,
  graph,
  visit,
  close,
}: {
  repo: string;
  name: string;
  /** Null when there is none, undefined while it is made. */
  gist: Gist | null | undefined;
  graph?: Atlas;
  visit: (id: string) => void;
  close: () => void;
}) {
  const [places, setPlaces] = React.useState<Stop[]>();
  const stops = React.useMemo(
    () =>
      places && gist !== undefined
        ? [...opening(name, gist), ...places]
        : undefined,
    [places, gist, name],
  );
  const [failed, setFailed] = React.useState(false);
  const [at, setAt] = React.useState(0);
  const [playing, play] = React.useState(false);
  const card = React.useRef<HTMLElement>(null);
  const go = React.useRef(visit);
  go.current = visit;

  const load = React.useCallback(async () => {
    setFailed(false);
    const { data } = await api
      .GET("/tours", { params: { query: { repo } } })
      .catch(() => ({ data: undefined }));
    if (data) setPlaces(data);
    else setFailed(true);
  }, [repo]);
  React.useEffect(() => {
    card.current?.focus({ preventScroll: true });
    void load();
  }, [load]);

  const stop = stops?.[at];
  const last = !!stops && at === stops.length - 1;
  React.useEffect(() => {
    if (stop) go.current(stop.id);
  }, [stop]);
  React.useEffect(() => {
    if (!playing || !stop) return;
    if (last) {
      play(false);
      return;
    }
    const timer = setTimeout(() => setAt(at + 1), readingTime(stop));
    return () => clearTimeout(timer);
  }, [playing, stop, last]);
  const move = (to: number) => {
    if (!stops || to < 0 || to >= stops.length) return;
    play(false);
    setAt(to);
  };

  const node = stop && graph?.nodes.find((n) => n.id === stop.id);
  return (
    <aside
      ref={card}
      className="tour-card"
      aria-label="Guided tour"
      data-covers="bottom"
      tabIndex={-1}
      onKeyDown={(e) => {
        if (e.key === "Escape") close();
        else if (e.key === "ArrowRight") move(at + 1);
        else if (e.key === "ArrowLeft") move(at - 1);
        else return;
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      <div className="tour-top">
        <Icon name="tour" size={15} />
        <span>
          Guided tour
          {!!stops?.length && ` · ${at + 1} of ${stops.length}`}
        </span>
        <button aria-label="Close the tour" title="Close" onClick={close}>
          <Icon name="close" size={16} />
        </button>
      </div>
      {stop ? (
        <>
          <div aria-live="polite">
            <h3>{stop.title}</h3>
            {node && (
              <p className="tour-place">
                <span>{node.kind.replace(/_/g, " ")}</span>
                <b>{node.name}</b>
                {node.path && <small title={node.path}>{node.path}</small>}
              </p>
            )}
            <p>{stop.note}</p>
            {stop.ideas && (
              <dl className="tour-ideas">
                {stop.ideas.map((idea) => (
                  <React.Fragment key={idea.name}>
                    <dt>{idea.name}</dt>
                    <dd>{idea.text}</dd>
                  </React.Fragment>
                ))}
              </dl>
            )}
          </div>
          <div className="tour-steps">
            <div role="group" aria-label="Stops">
              {stops!.map((s, i) => (
                <button
                  key={i}
                  className="tour-dot"
                  aria-label={`Stop ${i + 1}: ${s.title}`}
                  aria-current={i === at ? "step" : undefined}
                  title={s.title}
                  onClick={() => move(i)}
                />
              ))}
            </div>
            {!last && (
              <button aria-pressed={playing} onClick={() => play(!playing)}>
                {playing ? "Pause" : "Play"}
              </button>
            )}
            <button disabled={!at} onClick={() => move(at - 1)}>
              Back
            </button>
            {last ? (
              <button className="primary" onClick={close}>
                Finish
              </button>
            ) : (
              <button className="primary" onClick={() => move(at + 1)}>
                Next
              </button>
            )}
          </div>
        </>
      ) : failed ? (
        <div className="tour-steps" role="alert">
          <p>The tour could not be made. Check the connection.</p>
          <button onClick={load}>Try again</button>
        </div>
      ) : (
        <p role="status">
          {stops
            ? "This project has no code yet that a tour could show."
            : "Finding the places worth seeing first…"}
        </p>
      )}
    </aside>
  );
}
