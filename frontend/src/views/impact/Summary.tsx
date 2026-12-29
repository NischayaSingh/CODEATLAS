import React from "react";
import type { components } from "../../api/schema";
import type { Standing } from "../../lib/detection";
import {
  broken,
  affected,
  fixing,
  inShort,
  isBroken,
  predicted,
  preferred,
  testing,
} from "../../lib/summary";
import { names, unverified, type Syntax } from "../../lib/syntax";
import type { Analysis, Go } from "./Findings";
import { Corrected, Told, type Mending, type Repair } from "./Mend";
import Written, { type NewTest } from "./NewTest";
import Prefer from "./Prefer";
import "./summary.css";

type Detection = components["schemas"]["Detection"];

/** Who says it. The two are never mixed: one looked it up, the other expects it. */
const By = ({ ai }: { ai?: boolean }) => (
  <i className={"tag by " + (ai ? "ai" : "rules")}>
    {ai ? "AI prediction" : "Static analysis"}
  </i>
);

/** What a new test has to try. */
export type Tried = components["schemas"]["Predicted"];

/** Jumps to where all of it stands. */
export const Jump = ({
  to,
  children,
}: {
  to: string;
  children: React.ReactNode;
}) => (
  <button
    className="where"
    onClick={() =>
      document
        .getElementById(to)
        ?.scrollIntoView({ behavior: "smooth", block: "start" })
    }
  >
    {children}
  </button>
);

/** Every other file that the edit gets to, and the line in it that says why. */
function Others({ a, go }: { a?: Analysis; go: Go }) {
  const [all, showAll] = React.useState(false);
  const { says, groups } = affected(a);
  if (!says) return null;
  const count = groups.reduce((n, g) => n + g.files.length, 0);
  let left = all ? count : 6;
  return (
    <div className="others">
      <h5>Which other files are affected</h5>
      <p>{says}</p>
      <div className={all ? "all" : undefined}>
        {groups.map((g) => {
          const shown = g.files.slice(0, left);
          left -= shown.length;
          return (
            shown.length > 0 && (
              <section key={g.title} className={g.bad ? "bad" : undefined}>
                <b>
                  {g.title} ({g.files.length})
                </b>
                <ul className="spots">
                  {shown.map((f) => (
                    <li key={f.path}>
                      <button
                        className="where"
                        onClick={() => go(f.path, f.line, f.version)}
                      >
                        {f.path}:{f.line}
                      </button>
                      {f.test && <i className="tag">Test</i>}
                      <small>{f.says}</small>
                    </li>
                  ))}
                </ul>
              </section>
            )
          );
        })}
      </div>
      {count > 6 && (
        <button aria-expanded={all} onClick={() => showAll(!all)}>
          {all ? "Show fewer" : `Show all ${count} files`}
        </button>
      )}
      {count > 0 && (
        <p className="fine">
          Found without AI, by following from your edit who imports, calls or
          uses it, file by file.
        </p>
      )}
    </div>
  );
}

/** Both answers about an edit in one place: which one to go by, what is broken, what will go wrong for which
 *  input, how to test it and how to fix it. The details stand below. */
export default function Summary({
  a,
  syntax,
  failed,
  waits,
  model,
  agreed,
  agree,
  detecting,
  mending,
  asking,
  writing,
  unanswered,
  answer,
  outdated,
  fix,
  test,
  proving = false,
  unproven = "",
  ask,
  correct,
  prove,
  use,
  go,
}: {
  /** The analysis of the draft on the screen, once there is one. */
  a?: Analysis;
  syntax?: Syntax;
  /** Why there is no analysis. */
  failed?: string;
  waits?: boolean;
  model?: string;
  agreed: boolean;
  agree: (yes: boolean) => void;
  /** Where asking what the edit changes stands, and where correcting it does. */
  detecting: Standing;
  mending: Standing;
  /** Whether the model is reading, or writing, right now. */
  asking: boolean;
  writing: boolean;
  /** Why the model did not answer. */
  unanswered: string;
  /** What the model said about the draft on the screen, if it was asked. */
  answer?: Detection;
  /** Whether it was only asked about an earlier one. */
  outdated: boolean;
  /** The corrected code for the draft on the screen. */
  fix?: Mending;
  /** The test that the AI wrote for the draft on the screen. */
  test?: NewTest;
  /** Whether it is writing one right now, and why it did not. */
  proving?: boolean;
  unproven?: string;
  ask: () => void;
  correct: () => void;
  prove?: (predicted: Tried) => void;
  use: (r: Repair) => void;
  go: Go;
}) {
  const bad = isBroken(a, syntax);
  const first = broken({ a, syntax, failed, waits });
  const second = predicted({
    model,
    agreed,
    asking,
    failed: unanswered,
    answer,
    outdated,
    broken: bad,
  });
  const doubtful = unverified(syntax);
  // While it is asked again, or when that failed, its last answer is not repeated.
  const heard = asking || unanswered ? undefined : answer;
  const short = inShort(heard);
  const third = testing(a, heard);
  const fourth = fixing(fix, bad);
  const prefer = preferred(a, heard, model);
  const { suggested } = third;
  const consent = !!model && (
    <label className="detect-consent">
      <input
        type="checkbox"
        checked={agreed}
        onChange={(e) => agree(e.target.checked)}
      />
      <span>
        When I press a button here, send the edited code, code that it is
        connected to and nearby tests to <b>{model}</b>
      </span>
    </label>
  );
  return (
    <section id="area-summary" className="summary" aria-label="Summary">
      <h3>Summary of your edit</h3>
      {prefer && <Prefer of={prefer} title="Which answer to go by" />}
      <ol>
        <li className={first.tone}>
          <h4>
            What is broken <By />
          </h4>
          <p role="status">{first.says}</p>
          {first.spots.length > 0 && (
            <ul className="spots">
              {first.spots.map((s, i) => (
                <li key={i}>
                  <button
                    className="where"
                    onClick={() => go(s.path, s.line, s.version)}
                  >
                    {s.path}:{s.line}
                  </button>
                  <small>{s.says}</small>
                </li>
              ))}
            </ul>
          )}
          {doubtful.length > 0 && (
            <p className="fine">
              <b>Syntax not confirmed.</b>{" "}
              {doubtful.map((u) => `${names([u.path])}: ${u.why}.`).join(" ")}{" "}
              It may not work at all.
            </p>
          )}
          {first.more > 0 && (
            <Jump to="area-rules">{first.more} more places</Jump>
          )}
          <Others a={a} go={go} />
        </li>
        <li className={second.tone}>
          <h4>
            What will go wrong, and for which input <By ai />
          </h4>
          <p role="status">
            <Told text={second.says} />
          </p>
          {second.findings.map((f, i) => (
            <dl key={i}>
              <dt>Input</dt>
              <dd>
                <Told text={f.trigger} />
              </dd>
              <dt>Before</dt>
              <dd>
                <Told text={f.before} />
              </dd>
              <dt>Your edit</dt>
              <dd>
                <b>
                  <Told text={f.after} />
                </b>
                {!f.held && (
                  <small>
                    {" "}
                    Needs verification: not all of it was found in the code.
                  </small>
                )}
              </dd>
            </dl>
          ))}
          {second.more > 0 && (
            <Jump to="area-ai">{second.more} more in the AI answer</Jump>
          )}
          {short && (
            <p className="in-short">
              <b>In simple words:</b> <Told text={short} />
            </p>
          )}
          {consent}
          {model !== "" && (
            <button
              className={bad ? "" : "primary"}
              disabled={!detecting.can || writing}
              aria-busy={asking}
              onClick={ask}
            >
              {asking ? "Asking the model…" : "Detect impact with AI"}
            </button>
          )}
        </li>
        <li>
          <h4>How to test it</h4>
          {suggested && (
            <div className="try">
              <By ai />{" "}
              {suggested.existing && suggested.path ? (
                <button
                  className="where"
                  onClick={() => go(suggested.path!, suggested.line || 1)}
                >
                  {suggested.name}
                </button>
              ) : (
                <>
                  The AI found no test that tries this, and suggests writing
                  one: <b>{suggested.name}</b>
                </>
              )}
              <dl>
                <dt>Input</dt>
                <dd>
                  <Told text={suggested.input} />
                </dd>
                <dt>Before</dt>
                <dd>
                  <Told text={suggested.before} />
                </dd>
                <dt>Your edit</dt>
                <dd>
                  <Told text={suggested.after} />
                </dd>
              </dl>
              {!suggested.existing && prove && (
                <>
                  {test && <Written of={test} />}
                  {unproven && (
                    <p role="status" className="detect-state stale">
                      The AI wrote no test. {unproven}
                    </p>
                  )}
                  {test?.status !== "checker" && (
                    <button
                      disabled={!agreed || proving || asking || writing}
                      aria-busy={proving}
                      onClick={() =>
                        prove({
                          name: suggested.name,
                          input: suggested.input,
                          before: suggested.before,
                          after: suggested.after,
                          path: third.about,
                        })
                      }
                    >
                      {proving
                        ? "Writing the test…"
                        : test
                          ? "Write another one"
                          : "Write this test with AI"}
                    </button>
                  )}
                  {!test && (
                    <p className="fine">
                      {agreed
                        ? `This asks ${model} once more. It gets the same code and the names of the packages the project uses.`
                        : "Agree above to send the code first."}
                    </p>
                  )}
                </>
              )}
            </div>
          )}
          <div className="try">
            <By />{" "}
            {third.known.length ? (
              <>
                Run {third.known.length === 1 ? "this test" : "these tests"}{" "}
                first:
                <ul className="spots">
                  {third.known.map((t) => (
                    <li key={t.path + t.name}>
                      <button
                        className="where"
                        onClick={() => go(t.path, t.line)}
                      >
                        {t.name}
                      </button>
                      {t.dead && (
                        <small>
                          Its file cannot load until the edit is repaired
                        </small>
                      )}
                      {t.fails && !t.dead && (
                        <small>It fails for certain until then</small>
                      )}
                      {t.guess && <small>A guess: no link was found</small>}
                    </li>
                  ))}
                </ul>
                {third.more > 0 && (
                  <Jump to="area-rules">{third.more} more tests</Jump>
                )}
              </>
            ) : (
              third.says || "Looking for tests that reach your edit…"
            )}
          </div>
          {!suggested && (
            <p className="fine">
              The AI suggests a test when it has an answer.
            </p>
          )}
        </li>
        <li className={fourth?.tone}>
          <h4>
            How to fix it <By ai />
          </h4>
          <p role="status" className={"detect-state " + mending.tone}>
            {mending.says ||
              fourth?.says ||
              (model === ""
                ? "No AI model is set up here, so there is no suggested fix."
                : "The AI writes corrected code. CodeAtlas tries it on a copy first, and shows it only if it passes.")}
          </p>
          {!!fix?.repairs?.length && (
            <ul className="findings">
              {fix.repairs.map((r, i) => (
                <Corrected
                  key={i}
                  of={r}
                  label="Checked by CodeAtlas"
                  main={i === 0}
                  act={
                    r.files.every((f) => f.original)
                      ? "Use this code"
                      : "Use this code and check it"
                  }
                  folded
                  use={use}
                  go={go}
                />
              ))}
            </ul>
          )}
          {model !== "" && (
            <button
              className={bad && !fix?.repairs?.length ? "primary" : ""}
              disabled={!mending.can || writing || asking}
              aria-busy={writing}
              title="The AI compares your edit with the original, says what is wrong and writes the corrected code. CodeAtlas checks that code before you see it."
              onClick={correct}
            >
              {writing ? "Correcting…" : "Fix with AI"}
            </button>
          )}
        </li>
      </ol>
    </section>
  );
}
