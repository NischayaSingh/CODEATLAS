import React from "react";
import { Icon } from "../../components/Icons";
import type { Syntax } from "../../lib/syntax";
import type { Go } from "./Findings";

/** What a parser cannot read in the draft on the screen, and what follows from it. */
export function Broken({
  syntax,
  go,
  role = "alert",
  children,
}: {
  syntax: Syntax;
  go: Go;
  /** Where the same is said twice, it is read out once. */
  role?: "alert" | "note";
  children?: React.ReactNode;
}) {
  return (
    <div className="bench-alert broken" role={role}>
      <Icon name="alert" size={16} />
      <div>
        <b>{syntax.headline}</b>
        <ul>
          {syntax.errors!.map((e) => (
            <li key={e.path}>
              <button className="where" onClick={() => go(e.path, e.line)}>
                {e.path}:{e.line}
                {e.column ? ":" + e.column : ""}
              </button>{" "}
              {e.text}.{e.source?.trim() && <code>{e.source.trim()}</code>}
              <small>
                {e.certain === false
                  ? "That may be a limit of CodeAtlas rather than a mistake."
                  : `Confirmed by a parser: ${e.parser}.`}
                {e.earlier && " The original cannot be parsed either."}
              </small>
            </li>
          ))}
        </ul>
        {children}
      </div>
    </div>
  );
}

/** Findings about an earlier draft, put away while the present one cannot be parsed.
 *  Beside a syntax error, even a greyed out finding reads like one about it. */
export function Earlier({
  hide,
  says,
  children,
}: {
  hide: boolean;
  says: string;
  children: React.ReactNode;
}) {
  if (!hide) return <>{children}</>;
  return (
    <details className="earlier">
      <summary>{says}. It is not about the draft that you see</summary>
      {children}
    </details>
  );
}
