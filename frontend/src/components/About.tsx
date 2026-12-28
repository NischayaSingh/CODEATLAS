import React from "react";
import type { Gist } from "../lib/gist";
import { Icon } from "./Icons";
import "./about.css";

type Pick = (id: string) => void;

/** The things a project is about, each with where to find it. */
export function Ideas({ gist, pick }: { gist: Gist; pick: Pick }) {
  return (
    <ul className="gist-ideas">
      {gist.ideas!.map((idea) => (
        <li key={idea.name}>
          <button onClick={() => pick(idea.id)} title="Show it in the code">
            {idea.name}
          </button>
          <span>{idea.text}</span>
        </li>
      ))}
    </ul>
  );
}

export function Abilities({ gist, pick }: { gist: Gist; pick: Pick }) {
  return (
    <ul className="gist-ideas">
      {gist.does!.map((a) => (
        <li key={a.title + a.id}>
          <button onClick={() => pick(a.id)} title="Show it in the code">
            {a.title}
          </button>
          <span>{a.text}</span>
        </li>
      ))}
    </ul>
  );
}

/** One piece of work, from where it arrives to where its data is kept. */
export function Journey({ gist, pick }: { gist: Gist; pick: Pick }) {
  return (
    <ol className="gist-journey">
      {gist.journey!.map((step) => (
        <li key={step.id}>
          <button onClick={() => pick(step.id)} title="Show it in the code">
            {step.name}
          </button>
          <span>{step.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** What a project is about, in the place of the inspector while nothing is selected. */
export function About({
  name,
  gist,
  threeD,
  pick,
  tour,
  more,
  close,
}: {
  name: string;
  gist: Gist | null | undefined;
  threeD: boolean;
  pick: Pick;
  tour: () => void;
  more: () => void;
  close: () => void;
}) {
  return (
    <aside
      className="inspector about"
      aria-label="About this project"
      data-covers={threeD ? "right" : undefined}
    >
      <div className="inspector-heading">
        <span>Project</span>
        <h2 title={name}>{name}</h2>
        <button
          aria-label="Close the project summary"
          title="Close"
          onClick={close}
        >
          <Icon name="close" size={16} />
        </button>
      </div>
      {gist ? (
        <>
          <p className="about-lead">{gist.about}</p>
          <p className="about-shape">
            {gist.shape}
            {gist.source && ` The opening is from its ${gist.source}.`}
          </p>
          {!!gist.ideas?.length && (
            <details open>
              <summary>Main ideas</summary>
              <Ideas gist={gist} pick={pick} />
            </details>
          )}
          {!!gist.does?.length && (
            <details open={!gist.ideas?.length}>
              <summary>What it does</summary>
              <Abilities gist={gist} pick={pick} />
            </details>
          )}
          {!!gist.journey?.length && (
            <details>
              <summary>How work moves through it</summary>
              <Journey gist={gist} pick={pick} />
            </details>
          )}
          <div className="about-next">
            <button className="primary" onClick={tour}>
              Take the tour
            </button>
            <button onClick={more}>More in Insights</button>
          </div>
        </>
      ) : (
        <p role="status">
          {gist === null
            ? "The summary could not be made. Check the connection."
            : "Reading what this project is about…"}
        </p>
      )}
    </aside>
  );
}
