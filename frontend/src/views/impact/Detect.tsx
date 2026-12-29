import React from "react";
import type { components } from "../../api/schema";
import { Icon } from "../../components/Icons";
import { modelChanged, useKnownModel } from "../../lib/assistant";
import { api } from "../../lib/client";
import { mending, partly, standing } from "../../lib/detection";
import { preferred } from "../../lib/summary";
import type { Drafts } from "../../lib/drafts";
import { Newest } from "../../lib/newest";
import { about, confirmed, names, type Syntax } from "../../lib/syntax";
import { Earlier } from "./Broken";
import Compared from "./Compared";
import { Evidence, type Analysis, type Go } from "./Findings";
import { Mended, Told, type Mending, type Repair } from "./Mend";
import type { NewTest } from "./NewTest";
import Prefer from "./Prefer";
import Summary, { type Tried } from "./Summary";
import "./detect.css";

type Schemas = components["schemas"];
type Detection = Schemas["Detection"];
type Detected = Schemas["Detected"];

/** Which project's code the reader agreed to send to which model, until the page is
 *  loaded again. Another model may take over, such as after signing out. */
const agreedTo = new Set<string>();
const file = (path: string) => path.split("/").pop();
const plural = (n: number, one: string) => n + " " + one + (n === 1 ? "" : "s");

/** What the AI has said, for whoever scores the edit. */
export type Heard = {
  revision: number;
  /** How many changes in behaviour it found. */
  count: number;
  /** The risk with that answer in it, if it tells something new. */
  risk?: Schemas["Risk"] | null;
};

export type Parts = {
  summary?: React.ReactNode;
  answer?: React.ReactNode;
  compared?: React.ReactNode;
  conclusion?: React.ReactNode;
};

/** Has a language model find what the draft changes, and correct a draft that went wrong.
 *  For the first it gets code and no finding of the rules, and nothing is shown in its
 *  place when it does not answer. The two answers are compared afterwards. */
export default function Detect({
  drafts,
  go,
  found,
  syntax,
  learn,
  use,
  a,
  unread,
  waits,
  layout,
}: {
  drafts: Drafts;
  go: Go;
  /** What the static analysis says about the draft on the screen. It is shown beside
   *  the model's answer, and never sent with the question. */
  a?: Analysis;
  /** Why there is no such analysis, if it failed. */
  unread?: string;
  /** Whether it waits until somebody asks for it. */
  waits?: boolean;
  /** Where each part goes. They belong together, and stand far apart on the screen. */
  layout: (parts: Parts) => React.ReactNode;
  /** What the parsers say about the draft on the screen, once that is known. */
  syntax?: Syntax;
  /** Told what the server found when it looked at the draft of a question. */
  learn: (syntax: Syntax) => void;
  /** Told what the shown answer comes to, and about which revision. */
  found: (heard: Heard) => void;
  /** Puts corrected code into the editor. */
  use: (r: Repair) => Promise<void>;
}) {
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
  const edited = drafts.edited().length;
  const broken = edited ? confirmed(syntax) : [];
  const blocked = broken.length > 0 && broken.length >= edited;
  const agreeTo = (yes: boolean) => {
    if (yes) agreedTo.add(pair);
    else agreedTo.delete(pair);
    redraw();
  };
  const [fixing, setFixing] = React.useState<number>();
  const [unfixed, setUnfixed] = React.useState("");
  const [fix, setFix] = React.useState<Mending>();
  const [used, setUsed] = React.useState<{ title: string; tick: number }>();
  const [proving, setProving] = React.useState<number>();
  const [unproven, setUnproven] = React.useState("");
  const [test, setTest] = React.useState<NewTest>();
  // Corrected code for an earlier draft would undo what was typed since.
  const corrected = about(fix, tick);
  React.useEffect(() => {
    setUnfixed("");
    setUnproven("");
  }, [tick]);
  const repair = mending({
    model,
    edited,
    agreed,
    broken: broken.length,
    tick,
    asking: fixing,
    answered: !!corrected,
    failed: unfixed,
    used,
  });
  const now = standing({
    model,
    edited,
    broken: broken.length,
    agreed,
    tick,
    asking,
    answered: answer?.revision,
    failed,
  });

  async function ask() {
    running.current?.abort();
    const controller = (running.current = new AbortController());
    setProving(undefined);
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
      if (data.syntax) learn(data.syntax);
      if (data.status === "unavailable") throw Error(data.note);
      // No model was asked, so this is no answer that could take the place of one.
      if (data.status === "blocked") return;
      const before = newest.current.value;
      // An early question can be answered after a later one.
      if (!newest.current.take(data.revision!, data)) return;
      if (before?.findings?.length) setEarlier(before);
      setAnswer(data);
      found({
        count: data.findings?.length ?? 0,
        revision: data.revision!,
        risk: data.versus?.risk,
      });
    } catch (e) {
      if (controller.signal.aborted) return;
      setFailed(e instanceof Error ? e.message : String(e));
    } finally {
      if (running.current === controller) setAsking(undefined);
    }
  }

  async function correct() {
    running.current?.abort();
    const controller = (running.current = new AbortController());
    setAsking(undefined);
    setProving(undefined);
    setFixing(drafts.tick);
    setUnfixed("");
    setUsed(undefined);
    // What the AI found itself is part of what there is to put right.
    const seen = about(answer, drafts.tick)?.findings ?? [];
    try {
      const { data, error, response } = await api.POST("/drafts/mend", {
        body: {
          ...drafts.body(""),
          watch: [],
          consent: true,
          to: model!,
          about: seen
            .slice(0, 4)
            .map((f) => `${f.change} Before: ${f.before} After: ${f.after}`),
        },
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
      if (data.syntax) learn(data.syntax);
      if (data.status === "unavailable") throw Error(data.note);
      setFix(data);
    } catch (e) {
      if (controller.signal.aborted) return;
      setUnfixed(e instanceof Error ? e.message : String(e));
    } finally {
      if (running.current === controller) setFixing(undefined);
    }
  }

  /** Has the AI write the test that it suggests. Nobody runs it here. */
  async function prove(predicted: Tried) {
    running.current?.abort();
    const controller = (running.current = new AbortController());
    setProving(drafts.tick);
    setUnproven("");
    try {
      const { data, error, response } = await api.POST("/drafts/test", {
        body: {
          ...drafts.body(""),
          watch: [],
          consent: true,
          to: model!,
          predicted,
        },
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
      setTest(data);
    } catch (e) {
      if (controller.signal.aborted) return;
      setUnproven(e instanceof Error ? e.message : String(e));
    } finally {
      if (running.current === controller) setProving(undefined);
    }
  }

  /** Takes a repair over, and has the AI say what the edit does now. */
  async function take(r: Repair) {
    await use(r);
    setUsed({ title: r.title.replaceAll("`", ""), tick: drafts.tick });
    if (drafts.edited().length) await ask();
  }

  const reading = now.tone === "busy";
  const writing = repair.tone === "busy";
  // Without an edit there is nothing to say, but that a repair led back to the original.
  if (!edited)
    return layout({
      summary: repair.says && (
        <section className="detect" aria-label="AI detection">
          <p role="status" className="detect-state">
            {repair.says}
          </p>
        </section>
      ),
    });
  const heard = about(answer, tick);
  // While it is asked again, or when that failed, its last answer decides nothing.
  const prefer = preferred(a, reading || failed ? undefined : heard, model);
  return layout({
    summary: (
      <Summary
        a={a}
        syntax={syntax}
        failed={unread}
        waits={waits}
        model={model}
        agreed={agreed}
        agree={agreeTo}
        detecting={now}
        mending={repair}
        asking={reading}
        writing={writing}
        unanswered={reading ? "" : failed}
        answer={heard}
        outdated={!!answer && answer.revision !== tick}
        blocked={blocked}
        partial={partly(broken.length, edited)}
        fix={corrected}
        test={about(test, tick)}
        proving={proving === tick}
        unproven={unproven}
        ask={ask}
        correct={correct}
        prove={prove}
        use={take}
        go={go}
      />
    ),
    answer: (
      <section id="area-ai" className="detect" aria-label="AI detection">
        <h3>AI answer</h3>
        <p className="fine">A language model read the code and predicts.</p>
        {!writing && (
          <p role="status" className={"detect-state " + now.tone}>
            {now.says}
          </p>
        )}
        {!answer && !reading && !failed && !corrected && (
          <p>
            {blocked
              ? "There is no answer. Code with a syntax error cannot run, so there is nothing to predict."
              : model === ""
                ? "There is no answer without an AI model. The static analysis works without one."
                : "Nothing yet. Press “Detect impact with AI” in the summary, and the answer stands here."}
          </p>
        )}
        {corrected && <Mended of={corrected} use={take} go={go} />}
        {answer && (
          <Prediction
            of={answer}
            earlier={earlier}
            tick={tick}
            broken={broken.length > 0}
            go={go}
          />
        )}
      </section>
    ),
    compared: (
      <Compared
        of={broken.length && !heard ? undefined : answer?.versus}
        model={answer?.model}
        stale={!!answer?.versus && answer.revision !== tick}
        go={go}
      />
    ),
    conclusion: prefer && (
      <Prefer
        of={prefer}
        title="Conclusion: which is more reliable for this edit"
        whole
      />
    ),
  });
}

/** An answer, as what it is: about the draft on the screen, or about an earlier one. */
export function Prediction({
  of,
  earlier,
  tick,
  broken,
  go,
}: {
  of: Detection;
  earlier?: Detection;
  tick: number;
  /** Whether a file of the draft on the screen cannot be parsed. */
  broken: boolean;
  go: Go;
}) {
  const now = about(of, tick);
  return (
    <Earlier
      hide={broken && !now}
      says={`Earlier prediction, about draft revision ${of.revision}`}
    >
      <Answer of={of} earlier={earlier} stale={!now} go={go} />
    </Earlier>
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
  const outside = of.outside ?? [];
  const rejected = of.rejected ?? [];
  const sent = of.sent ?? [];
  const unsent = of.unsent ?? [];
  // Uses that do not fit are looked up in the code. A model that says nothing about them
  // must not make the edit look harmless.
  const breaks = of.versus?.breaks ?? 0;
  const misfits = `${plural(breaks, "use")} of this code no longer ${breaks === 1 ? "fits" : "fit"}`;
  const without = confirmed(of.syntax);
  return (
    <div className={stale ? "report-stale" : undefined}>
      {stale && <i className="tag">Out of date</i>}
      {without.length > 0 && (
        <p>
          <b>Incomplete.</b> This is about {names(of.covers ?? [])} only.{" "}
          {names(without.map((e) => e.path))} could not be parsed, so the model
          was not asked what that edit does.
        </p>
      )}
      <p className="fine">
        Answered by <b>{of.model}</b>
        {of.answered_by && ` (${of.answered_by})`} in {of.seconds} s, about
        draft revision {of.revision}
        {of.requests! > 1 && ", after it asked for more code"}
      </p>
      {of.status === "unclear" && (
        <p className="bench-alert soft">
          <Icon name="alert" size={16} />
          <span>
            <b>The AI could not tell what this edit changes.</b>{" "}
            <Told text={of.reason ?? ""} />{" "}
            {breaks
              ? `The static analysis did find something: ${misfits}. Go by that.`
              : "That does not mean the edit is safe."}
          </span>
        </p>
      )}
      {of.status === "none" && breaks > 0 && (
        <p className="bench-alert soft">
          <Icon name="alert" size={16} />
          <span>
            <b>This edit breaks something, although the AI saw no change.</b> By
            the static analysis, {misfits}. Go by that. The AI said:{" "}
            <Told text={of.reason ?? ""} />
          </span>
        </p>
      )}
      {of.status === "none" && !breaks && (
        <p>
          <b>
            {outside.length
              ? "Nothing in this project behaves differently, by what the model says."
              : "The model reports no change in behaviour."}
          </b>{" "}
          <Told text={of.reason ?? ""} />{" "}
          {earlier &&
            earlier.revision !== of.revision &&
            `For revision ${earlier.revision} it had ${plural(earlier.findings!.length, "finding")}. `}
          This is its opinion of {without.length ? "these files" : "this draft"}{" "}
          and no proof. A test can tell.
        </p>
      )}
      {of.status === "rejected" && (
        <p>
          <b>The model answered, but nothing it said held up.</b> So there is no
          finding to show, and that does not mean the edit is safe.
          {breaks > 0 && ` By the static analysis, ${misfits}.`}
        </p>
      )}
      <ul className="findings">
        {findings.map((f, i) => (
          <Finding key={i} f={f} go={go} />
        ))}
      </ul>
      {outside.length > 0 && (
        <details>
          <summary>
            Matters only to code outside this project ({outside.length})
          </summary>
          <p className="fine">
            The model speaks of a call that is not in this project. Every known
            call here passes what is asked for.
          </p>
          <ul className="findings">
            {outside.map((f, i) => (
              <Finding key={i} f={f} go={go} />
            ))}
          </ul>
        </details>
      )}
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
      {unsent.length > 0 && (
        <details>
          <summary>
            Not sent, for lack of room: other code that uses what you edited (
            {unsent.length})
          </summary>
          <ul className="plain">
            {unsent.map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </details>
      )}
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
          Only this code, the edited lines and the names of what you took out.
          No score, finding or verdict of the static preview was sent.
        </p>
      </details>
      {findings.length + outside.length > 0 && (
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
      <b>
        <Told text={f.change} />
      </b>
      <i className="tag">
        {held
          ? "AI prediction · quotes checked"
          : "AI hypothesis · needs verification"}
      </i>
      <dl>
        <dt>For this input</dt>
        <dd>
          <Told text={f.trigger} />
        </dd>
        <dt>Original</dt>
        <dd>
          <Told text={f.before} />
        </dd>
        <dt>Draft</dt>
        <dd>
          <Told text={f.after} />
        </dd>
        <dt>Affects</dt>
        <dd>
          <b>
            <Told text={f.affected_workflow} />
          </b>
          {f.also_affected?.length ? ", " + f.also_affected.join(", ") : ""}
        </dd>
      </dl>
      {f.evidence.slice(0, 2).map((e, i) => (
        <Evidence key={i} of={e} says={e.shows} go={go} />
      ))}
      {f.evidence.length > 2 && (
        <details>
          <summary>
            {plural(f.evidence.length - 2, "more quote")} from the code
          </summary>
          {f.evidence.slice(2).map((e, i) => (
            <Evidence key={i} of={e} says={e.shows} go={go} />
          ))}
        </details>
      )}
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
