import React from "react";
import type { components } from "../../api/schema";
import { modelChanged, useKnownModel } from "../../lib/assistant";
import { api } from "../../lib/client";
import { standing } from "../../lib/detection";
import type { Drafts } from "../../lib/drafts";
import { Newest } from "../../lib/newest";
import { Evidence, type Go } from "./Findings";
import "./detect.css";

type Schemas = components["schemas"];
type Detection = Schemas["Detection"];
type Detected = Schemas["Detected"];

/** Which project's code the reader agreed to send to which model, until the page is
 *  loaded again. Another model may take over, such as after signing out. */
const agreedTo = new Set<string>();
const file = (path: string) => path.split("/").pop();
const plural = (n: number, one: string) => n + " " + one + (n === 1 ? "" : "s");

/** Has a language model find what the draft changes. It gets code and no finding of the
 *  rules, and nothing is shown in its place when it does not answer. */
export default function Detect({ drafts, go }: { drafts: Drafts; go: Go }) {
  const model = useKnownModel();
  const pair = drafts.repo + " " + model;
  const [, redraw] = React.useReducer((n: number) => n + 1, 0);
  const agreed = !!model && agreedTo.has(pair);
  const [asking, setAsking] = React.useState<number>();
  const [failed, setFailed] = React.useState("");
  const [answer, setAnswer] = React.useState<Detection>();
  /** The last answer before this one that had findings. */
  const [earlier, setEarlier] = React.useState<Detection>();
  const newest = React.useRef(new Newest<Detection>());
  const running = React.useRef<AbortController>();
  React.useEffect(() => () => running.current?.abort(), []);
  const tick = drafts.tick;
  const now = standing({
    model,
    edited: drafts.edited().length,
    agreed,
    tick,
    asking,
    answered: answer?.revision,
    failed,
  });

  async function ask() {
    running.current?.abort();
    const controller = (running.current = new AbortController());
    setAsking(drafts.tick);
    setFailed("");
    try {
      const { data, error, response } = await api.POST("/drafts/detect", {
        // What the rules found stays here: the model has to see it by itself.
        body: { ...drafts.body(""), watch: [], consent: true, to: model! },
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      if (response.status === 409) modelChanged();
      if (!data)
        throw Error(
          typeof detail === "string"
            ? detail + "."
            : `The server did not answer (${response.status}).`,
        );
      if (data.status === "unavailable") throw Error(data.note);
      const before = newest.current.value;
      // An early question can be answered after a later one.
      if (!newest.current.take(data.revision!, data)) return;
      if (before?.findings?.length) setEarlier(before);
      setAnswer(data);
    } catch (e) {
      if (controller.signal.aborted) return;
      setFailed(e instanceof Error ? e.message : String(e));
    } finally {
      if (running.current === controller) setAsking(undefined);
    }
  }

  return (
    <section className="detect" aria-label="AI detection">
      <div className="detect-head">
        <h3>
          AI detection <i className="tag">A language model reads the code</i>
        </h3>
        <button
          className="primary"
          disabled={!now.can}
          aria-busy={now.tone === "busy"}
          onClick={ask}
        >
          {now.tone === "busy" ? "Asking the model…" : "Detect impact with AI"}
        </button>
      </div>
      {model && (
        <label className="detect-consent">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(e) => {
              if (e.target.checked) agreedTo.add(pair);
              else agreedTo.delete(pair);
              redraw();
            }}
          />
          <span>
            When I press the button, send the edited code, code that it is
            connected to and nearby tests to <b>{model}</b>
          </span>
        </label>
      )}
      <p role="status" className={"detect-state " + now.tone}>
        {now.says}
      </p>
      {answer && (
        <Answer
          of={answer}
          earlier={earlier}
          stale={answer.revision !== tick}
          go={go}
        />
      )}
    </section>
  );
}

function Answer({
  of,
  earlier,
  stale,
  go,
}: {
  of: Detection;
  earlier?: Detection;
  stale: boolean;
  go: Go;
}) {
  const findings = of.findings ?? [];
  const rejected = of.rejected ?? [];
  const sent = of.sent ?? [];
  return (
    <div className={stale ? "report-stale" : undefined}>
      <p className="fine">
        Answered by <b>{of.model}</b> in {of.seconds} s, about draft revision{" "}
        {of.revision}
        {of.requests! > 1 && ", after it asked for more code"}
      </p>
      {of.status === "none" && (
        <p>
          <b>The model reports no change in behaviour.</b> {of.reason}{" "}
          {earlier &&
            earlier.revision !== of.revision &&
            `For revision ${earlier.revision} it had ${plural(earlier.findings!.length, "finding")}. `}
          This is its opinion of this draft and no proof. A test can tell.
        </p>
      )}
      {of.status === "rejected" && (
        <p>
          <b>The model answered, but nothing it said held up.</b> So there is no
          finding to show, and that does not mean the edit is safe.
        </p>
      )}
      <ul className="findings">
        {findings.map((f, i) => (
          <Finding key={i} f={f} go={go} />
        ))}
      </ul>
      {rejected.length > 0 && (
        <details>
          <summary>{plural(rejected.length, "finding")} left out</summary>
          <ul className="plain">
            {rejected.map((r, i) => (
              <li key={i}>{r}.</li>
            ))}
          </ul>
        </details>
      )}
      {of.note && <p className="fine">{of.note}</p>}
      <details>
        <summary>
          What the model was sent: {plural(sent.length, "excerpt")}
        </summary>
        <ul className="plain">
          {sent.map((s, i) => (
            <li key={i}>
              <button
                className="where"
                onClick={() => go(s.path, s.first, s.version)}
              >
                {s.path}:{s.first}–{s.last}
              </button>{" "}
              <small>
                {s.version}, {s.role}
              </small>
            </li>
          ))}
        </ul>
        <p className="fine">
          Only this code and the edited lines. No score, finding or verdict of
          the static preview was sent.
        </p>
      </details>
      {findings.length > 0 && (
        <p className="fine">
          A checked quote shows that this code exists. What happens to an input
          is the model’s prediction. No test was run.
        </p>
      )}
    </div>
  );
}

function Finding({ f, go }: { f: Detected; go: Go }) {
  const test = f.recommended_test;
  const held = !f.doubts.length;
  return (
    <li className={held ? "predicted" : "unsure"}>
      <b>{f.change}</b>
      <i className="tag">
        {held
          ? "AI prediction · quotes checked"
          : "AI hypothesis · needs verification"}
      </i>
      <dl>
        <dt>For this input</dt>
        <dd>{f.trigger}</dd>
        <dt>Original</dt>
        <dd>{f.before}</dd>
        <dt>Draft</dt>
        <dd>{f.after}</dd>
        <dt>Affects</dt>
        <dd>
          <b>{f.affected_workflow}</b>
        </dd>
      </dl>
      {f.evidence.map((e, i) => (
        <Evidence key={i} of={e} says={e.shows} go={go} />
      ))}
      {f.call_path.length > 0 && (
        <details open>
          <summary>
            How it gets there, {plural(f.call_path.length, "step")}
          </summary>
          <ol className="trace">
            {f.call_path.map((s, i) => (
              <li key={i}>
                <button
                  className="step"
                  onClick={() => go(s.path, s.line, s.version)}
                >
                  {s.caller} → {s.callee}
                  <small>
                    {file(s.path)}:{s.line}
                  </small>
                </button>
                <code>{s.text}</code>
              </li>
            ))}
          </ol>
        </details>
      )}
      <h4>
        Test it recommends <i className="tag">Not run</i>
      </h4>
      <p>
        {test.existing ? (
          <button className="where" onClick={() => go(test.path!, test.line!)}>
            {test.name}
          </button>
        ) : (
          <>
            <b>{test.name}</b>, to be written
          </>
        )}
        . {test.why}
      </p>
      <dl>
        <dt>Input</dt>
        <dd>{test.input}</dd>
        <dt>It predicts</dt>
        <dd>
          Original: {test.before}
          <br />
          Draft: {test.after}
        </dd>
      </dl>
      {f.unknowns.length > 0 && (
        <>
          <h4>What it assumes or could not see</h4>
          <ul className="plain">
            {f.unknowns.map((u, i) => (
              <li key={i}>{u}</li>
            ))}
          </ul>
        </>
      )}
      {!held && (
        <>
          <h4>Why this is only a hypothesis</h4>
          <ul className="plain">
            {f.doubts.map((d, i) => (
              <li key={i}>{d}.</li>
            ))}
          </ul>
        </>
      )}
    </li>
  );
}
