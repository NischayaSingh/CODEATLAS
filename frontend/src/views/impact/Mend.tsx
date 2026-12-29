import React from "react";
import type { components } from "../../api/schema";
import { base } from "../../lib/syntax";
import { Evidence, type Go } from "./Findings";

type Schemas = components["schemas"];
export type Mending = Schemas["Mending"];
export type Repair = Schemas["Repair"];

/** What a model wrote, with its code as code. */
export const Told = ({ text }: { text: string }) => (
  <>
    {text
      .split(/(`[^`]+`)/g)
      .map((part, i) =>
        /^`.+`$/.test(part) ? <code key={i}>{part.slice(1, -1)}</code> : part,
      )}
  </>
);

const SIGNS: Record<string, string> = {
  in: "+",
  out: "−",
  same: " ",
  gap: "⋯",
};
const NAMES: Record<string, string> = { in: "New line", out: "Taken out" };

/** Corrected code beside the draft, and the button that puts it into the editor. */
export function Corrected({
  of,
  label,
  main,
  act,
  folded = false,
  use,
  go,
}: {
  of: Repair;
  /** What the checks said of it. */
  label: string;
  main: boolean;
  /** What the button says. */
  act: string;
  /** Whether its lines are only shown when somebody asks for them. */
  folded?: boolean;
  use: (r: Repair) => void;
  go: Go;
}) {
  const files = of.files.map((f) => (
    <figure key={f.path}>
      <figcaption>
        <button
          className="where"
          onClick={() =>
            go(f.path, f.rows.find((r) => r.kind === "out")?.line || 1)
          }
        >
          {f.path}
        </button>{" "}
        {f.original && <small>the original text again</small>}
      </figcaption>
      <pre>
        {f.rows.map((r, i) => (
          <span key={i} className={r.kind}>
            <i aria-label={NAMES[r.kind]}>{SIGNS[r.kind]}</i>
            <i>{r.line || ""}</i>
            {r.text}
            {"\n"}
          </span>
        ))}
      </pre>
    </figure>
  ));
  return (
    <li className="corrected">
      <b>
        <Told text={of.title} />
      </b>
      <i className="tag good">✓ {label}</i>
      {of.why && (
        <p>
          <Told text={of.why} />
        </p>
      )}
      {folded ? (
        <details>
          <summary>Show its lines</summary>
          {files}
        </details>
      ) : (
        files
      )}
      <button className={main ? "primary" : ""} onClick={() => use(of)}>
        {act}
      </button>
    </li>
  );
}

/** What the AI says about an edit that went wrong, and the code it would have. */
export function Mended({
  of,
  use,
  go,
}: {
  of: Mending;
  use: (r: Repair) => void;
  go: Go;
}) {
  const { affected = [], repairs = [], rejected = [] } = of;
  const blind = new Set(of.syntax?.unchecked?.map((u) => u.path));
  return (
    <div className="mended" role="status">
      {of.what_changed && (
        <>
          <h4>What your edit did</h4>
          <p>
            <Told text={of.what_changed} />
          </p>
        </>
      )}
      {of.problem && (
        <>
          <h4>What is wrong with it</h4>
          <p>
            <Told text={of.problem} />
          </p>
        </>
      )}
      <h4>Corrected code</h4>
      {repairs.length > 0 ? (
        <ul className="findings">
          {repairs.map((r, i) => (
            <Corrected
              key={i}
              of={r}
              label={
                r.files.some((f) => blind.has(f.path))
                  ? "Every known use fits, syntax not confirmed"
                  : "Parsed, and every known use fits"
              }
              main={i === 0}
              act={
                r.files.every((f) => f.original)
                  ? "Use this code"
                  : "Use this code and check it"
              }
              use={use}
              go={go}
            />
          ))}
        </ul>
      ) : (
        <p>
          {rejected.length
            ? "The AI suggested code, but it did not hold up when it was checked, so it is not offered."
            : of.problem || affected.length
              ? "The AI wrote no corrected code for this."
              : "The AI has nothing to correct in this draft."}
        </p>
      )}
      {rejected.length > 0 && (
        <details>
          <summary>
            {rejected.length === 1
              ? "1 suggestion"
              : rejected.length + " suggestions"}{" "}
            left out
          </summary>
          <ul className="plain">
            {rejected.map((r, i) => (
              <li key={i}>{r}.</li>
            ))}
          </ul>
        </details>
      )}
      {affected.length > 0 && (
        <>
          <h4>What it breaks as it is now</h4>
          <ul className="findings">
            {affected.map((c, i) => (
              <li key={i} className="bad">
                <Told text={c.shows ?? ""} />
                <Evidence of={c} go={go} />
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="fine">
        By <b>{of.model}</b>
        {of.answered_by && ` (${of.answered_by})`} in {of.seconds} s
        {of.requests! > 1 && ", at the second try"}. CodeAtlas checked the
        corrected code and looked up each quoted line. The sentences are the
        model’s own. Nothing was run, and your draft changes only when you press
        a button.
      </p>
      <details>
        <summary>What the model was sent</summary>
        <ul className="plain">
          {(of.sent ?? []).map((s, i) => (
            <li key={i}>
              <button
                className="where"
                onClick={() => go(s.path, s.first, s.version)}
              >
                {base(s.path)}:{s.first}–{s.last}
              </button>{" "}
              <small>
                {s.version}, {s.role}
              </small>
            </li>
          ))}
        </ul>
        <p className="fine">
          This code, the edited lines, and what the parser and the check of all
          uses found wrong with the draft.
        </p>
      </details>
    </div>
  );
}
