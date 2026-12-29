import React from "react";
import type { components } from "../../api/schema";
import type { Go } from "./Findings";
import { Told } from "./Mend";

type Schemas = components["schemas"];
type Versus = Schemas["Versus"];
type Side = Schemas["Side"];
export type Track = Schemas["Track"];
type Group = Schemas["Group"];
/** The projects of the test, as a reader would call them. */
export const NAMED: { [project: string]: string } = {
  networkx: "networkx, a graph library",
  codeatlas: "CodeAtlas itself",
  sqlalchemy: "SQLAlchemy, a database library",
  pygments: "Pygments, a syntax highlighter",
  hub: "the Hugging Face Hub client",
  lending: "a lending desk",
  shop: "the sample shop",
};

const VERDICTS: Record<string, string> = {
  agree: "Same answer",
  differ: "Different answers",
  part: "The AI names fewer",
  model: "Only the AI says",
  rules: "Only the rules say",
};
/** One, two and three. */
export const listed = (all: string[]) =>
  all.length > 1 ? all.slice(0, -1).join(", ") + " and " + all.at(-1) : all[0];
const share = (n: number, of: number) => (of ? Math.round((100 * n) / of) : 0);

function Answer({ who, of, go }: { who: string; of: Side; go: Go }) {
  return (
    <div>
      <h5>
        {who}
        {typeof of.right === "boolean" && (
          <i className={"tag " + (of.right ? "good" : "bad")}>
            {of.right ? "✓ Right" : "✗ Wrong"}
          </i>
        )}
      </h5>
      <p>
        {of.says ? <Told text={of.says} /> : <em>Says nothing about this.</em>}
      </p>
      <span className="places">
        {(of.places ?? []).map((p, i) => (
          <button
            key={i}
            className="where"
            onClick={() => go(p.path!, p.line || 1, p.version)}
          >
            {p.path!.split("/").pop()}:{p.line}
          </button>
        ))}
      </span>
    </div>
  );
}

/** How often each side was right about edits whose outcome is known. Large projects
 *  are kept apart from small ones, as they tell more about the reader's. */
export function Record({ of, model }: { of: Track; model?: string }) {
  const parts = [true, false]
    .map((large) => of.groups.filter((g) => !!g.large === large))
    .filter((groups) => groups.length);
  const sum = (groups: Group[], one: (g: Group) => number) =>
    groups.reduce((n, g) => n + one(g), 0);
  const bar = (who: string, n: number[] | undefined, none: string) => (
    <td>
      {n?.[1] ? (
        <>
          <span className="bar">
            <span className={who} style={{ width: share(n[0], n[1]) + "%" }} />
          </span>
          <b>{share(n[0], n[1])}%</b>{" "}
          <small>
            {n[0]} of {n[1]}
          </small>
        </>
      ) : (
        <small>{none}</small>
      )}
    </td>
  );
  return (
    <div className="record">
      {parts.map((groups) => {
        const { large } = groups[0];
        const answers = sum(groups, (g) => g.answers);
        const on = groups.map((g) => g.asked_on ?? "").sort();
        const names = listed(
          groups.map(
            (g) => `${NAMED[g.project] ?? g.project} (${g.files} files)`,
          ),
        );
        return (
          <React.Fragment key={String(large)}>
            <table>
              <caption>
                {large ? "Large real projects" : "Small projects"},{" "}
                {sum(groups, (g) => g.edits)} edits
              </caption>
              <thead>
                <tr>
                  <th scope="col">Got it right</th>
                  <th scope="col">AI</th>
                  <th scope="col">Static analysis</th>
                </tr>
              </thead>
              <tbody>
                {groups[0].scores.map((s, i) => {
                  const all = (
                    key: "model" | "model_of" | "rules" | "rules_of",
                  ) => sum(groups, (g) => g.scores[i][key] ?? 0);
                  return (
                    <tr key={s.asks}>
                      <th scope="row">{s.asks}</th>
                      {bar(
                        "ai",
                        [all("model"), all("model_of")],
                        "Not asked yet",
                      )}
                      {bar(
                        "rules",
                        s.rules == null
                          ? undefined
                          : [all("rules"), all("rules_of")],
                        "Rules say nothing here",
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="fine">
              Edits to {names}.{" "}
              {answers
                ? `${of.model} (${of.answered_by}) was asked ${answers} times, last on ${on.at(-1)}.` +
                  (groups.every((g) => g.current)
                    ? ""
                    : " The question was improved since then, and these figures are from before.")
                : "The AI has no score for these edits yet, so nothing is known about how often it is right in projects of this size."}
            </p>
          </React.Fragment>
        );
      })}
      <p className="fine">
        The original and the edited code were both run, so what each edit does
        is known.
        {model &&
          model !== of.model &&
          ` ${model} answers here, and was not measured.`}
      </p>
    </div>
  );
}

/** What the AI and the fixed rules say about one edit, question by question. */
export default function Compared({
  of,
  model,
  stale,
  go,
}: {
  /** Nothing until the AI has answered. */
  of?: Versus | null;
  model?: string;
  stale: boolean;
  go: Go;
}) {
  const right = (side: "model" | "rules") => {
    const told = (of?.questions ?? [])
      .map((q) => q[side].right)
      .filter((x) => typeof x === "boolean");
    return `${told.filter(Boolean).length} of ${told.length}`;
  };
  return (
    <section
      id="area-compared"
      className={"compared" + (stale ? " report-stale" : "")}
      aria-label="AI and static analysis compared"
    >
      <h3>
        Compared
        {stale && <i className="tag">Out of date</i>}
      </h3>
      {!of ? (
        <p className="fine">
          When the AI has answered, its answer stands here beside the one of the
          static analysis, question by question.
        </p>
      ) : (
        <>
          <p>
            <b>
              {of.both
                ? `They agree on ${of.agree} of the ${of.both} questions that both answer` +
                  (of.part ? `, and in part on ${of.part} more.` : ".")
                : "The AI had no answer, so only the static analysis says something here."}
            </b>{" "}
            {of.known ? (
              <>
                This very edit was run to test CodeAtlas, so the right answers
                are known. The AI got {right("model")} right, the static
                analysis {right("rules")}.
              </>
            ) : (
              !!of.both &&
              "Neither saw the other’s answer. That both say the same is a good sign and no proof: only running the code tells."
            )}
          </p>
          {of.questions.map((q) => (
            <div key={q.asks} className={"question " + q.verdict}>
              <h4>
                {q.asks} <i className="tag">{VERDICTS[q.verdict]}</i>
              </h4>
              <div className="sides">
                <Answer who="AI" of={q.model} go={go} />
                <Answer who="Static analysis" of={q.rules} go={go} />
              </div>
              <p className="fine">{q.why}</p>
              {q.ran && (
                <p className="ran">
                  <b>When it was run:</b> {q.ran}
                </p>
              )}
            </div>
          ))}
          {of.track && (
            <details>
              <summary>
                How often each of them was right in our own test. These figures
                are not about your edit
              </summary>
              <Record of={of.track} model={model} />
            </details>
          )}
        </>
      )}
    </section>
  );
}
