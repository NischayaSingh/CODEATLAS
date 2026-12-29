import React from "react";
import type { components } from "../../api/schema";

type Preferred = components["schemas"]["Preferred"];
const WHOM = { rules: "Static analysis", model: "AI", neither: "A test" };

/** Which of the two answers to go by for this edit, and why. */
export default function Prefer({
  of,
  title,
  whole = false,
}: {
  of: Preferred;
  title: string;
  /** Whether what it rests on is shown at once. */
  whole?: boolean;
}) {
  const record = of.record ?? [];
  const rests = (
    <ul className="plain">
      {record.map((r) => (
        <li key={r}>{r}</li>
      ))}
    </ul>
  );
  return (
    <div className={"prefer " + of.side}>
      <h4>
        {title} <i className="tag">{WHOM[of.side]}</i>
      </h4>
      <p>
        <b>{of.says}</b> {of.why}
      </p>
      {record.length > 0 &&
        (whole ? (
          <>
            <h5>What this rests on</h5>
            {rests}
          </>
        ) : (
          <details>
            <summary>How often each was right about edits like this</summary>
            {rests}
          </details>
        ))}
    </div>
  );
}
