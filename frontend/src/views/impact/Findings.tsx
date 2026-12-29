import React from "react";
import { Answers } from "./Reasons";
import type { components } from "../../api/schema";
import { OfferCopilot } from "../../components/Account";
import { Icon } from "../../components/Icons";
import { entrances, isBroken } from "../../lib/summary";
import { atOnce, base, fits, numbers, scope, untested } from "../../lib/syntax";
import { Corrected, type Repair } from "./Mend";

type Schemas = components["schemas"];
export type Analysis = Schemas["Analysis"];
export type FileImpact = Schemas["FileImpact"];
type Hop = Schemas["Hop"];
type Proof = Schemas["Proof"];
/** Opens a line of a file: in the draft, or in the original where it differs. */
export type Go = (path: string, line: number, version?: string) => void;

const plural = (n: number, one: string, many = one + "s") =>
  n.toLocaleString() + " " + (n === 1 ? one : many);
const RELATIONS: Record<string, [string, string]> = {
  broken: [
    "Broken",
    "It cannot load, or uses the code in a way that no longer works",
  ],
  direct: ["Direct", "It uses the edited code itself"],
  indirect: ["Indirect", "It uses code that uses the edited code"],
  import: ["Import only", "It loads an edited file, but no use was found"],
};
const TONES: Record<string, string> = {
  High: "var(--danger)",
  Medium: "var(--warning)",
  Low: "var(--success)",
  None: "var(--success)",
};

function Where({
  path,
  line,
  version,
  go,
}: {
  path: string;
  line: number;
  version?: string;
  go: Go;
}) {
  if (!path) return null;
  return (
    <button className="where" onClick={() => go(path, line || 1, version)}>
      {path}
      {line ? ":" + line : ""}
    </button>
  );
}

/** Which text a line was read from. */
const Version = ({ of }: { of: string }) => (
  <i
    className={"version " + of}
    title={
      of === "draft"
        ? "Read from your draft"
        : "Read from the original, which your edits did not change"
    }
  >
    {of === "draft" ? "Draft" : "Original"}
  </i>
);

/** One line of code that shows something. A click opens it. */
export function Evidence({
  of,
  says,
  go,
}: {
  of?: Proof | null;
  says?: string;
  go: Go;
}) {
  if (!of?.path) return null;
  return (
    <div className="evidence">
      {says && <span>{says}</span>}
      <Version of={of.version} />
      <Where path={of.path} line={of.line} version={of.version} go={go} />
      {of.text && <code>{of.text}</code>}
    </div>
  );
}

/** Each step from the edit outwards, with the line that makes the link. */
export function Trace({ hops, go }: { hops: Hop[]; go: Go }) {
  if (!hops.length) return null;
  const first = hops[0].source;
  return (
    <ol className="trace">
      <li>
        <button
          className="step changed"
          disabled={!first.path}
          onClick={() => go(first.path!, first.line || 1, first.version)}
        >
          {first.name}
          <small>
            {first.path
              ? first.path.split("/").pop() + ":" + first.line
              : first.kind}
          </small>
        </button>{" "}
        <Version of={first.version!} />
      </li>
      {hops.map((h, i) => (
        <li key={i} className={h.broken ? "broken" : undefined}>
          <span className="spreads">
            <span aria-hidden="true">↓</span> {h.spreads}
            {h.confidence < 1 && (
              <em>
                {h.resolution === "heuristic" ? "inferred" : h.resolution},{" "}
                {Math.round(h.confidence * 100)}% sure
              </em>
            )}
          </span>
          <button
            className="step"
            onClick={() => go(h.path!, h.line || 1, h.version)}
          >
            {h.target.name}
            <small>
              {h.path?.split("/").pop()}:{h.line}
            </small>
          </button>{" "}
          <Version of={h.version!} />
          {h.snippet && <code title={h.kind}>{h.snippet}</code>}
          {h.broken && <p>{h.broken}.</p>}
        </li>
      ))}
    </ol>
  );
}

function AffectedFile({
  file,
  open,
  choose,
  go,
}: {
  file: FileImpact;
  open: boolean;
  choose: () => void;
  go: Go;
}) {
  const [name, about] = RELATIONS[file.relation];
  return (
    <li className={"affected " + file.relation} aria-current={open}>
      <button className="affected-head" aria-expanded={open} onClick={choose}>
        <b title="Estimated impact score">{file.estimate}%</b>
        <span>
          {file.path}
          <small>{file.why}</small>
        </span>
        <span className="tags">
          <i title={about}>{name}</i>
          {file.role === "test" && <i>Test</i>}
          {file.edited && <i>Also edited</i>}
        </span>
      </button>
      {open && (
        <div className="affected-body">
          <h4>How it gets there</h4>
          <Trace hops={file.trace} go={go} />
          <h4>
            Estimated impact score {file.estimate}%, from evidence that is{" "}
            {file.confidence}% certain
          </h4>
          <table className="factors">
            <tbody>
              {file.factors.map((f) => (
                <tr key={f.name}>
                  <th scope="row">{f.name}</th>
                  <td>{f.percent}%</td>
                  <td>{f.why}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="fine">
            The score is these numbers multiplied. It is not a probability.
          </p>
          {file.symbols.length > 1 && (
            <>
              <h4>Also in this file</h4>
              <ul className="also">
                {file.symbols.slice(1).map((s) => (
                  <li key={s.place.id}>
                    <button
                      className="where"
                      onClick={() =>
                        go(s.place.path!, s.place.line!, s.place.version)
                      }
                    >
                      {s.place.name}
                    </button>{" "}
                    {s.estimate}%
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </li>
  );
}

/** The three numbers, each with how it was worked out. */
function Numbers({ a, past }: { a: Analysis; past: number[] }) {
  const [open, setOpen] = React.useState("");
  const { reach, risk } = a;
  const says = numbers(a);
  const { whole, none, sure, read, unread } = scope(a);
  const tile = (
    key: string,
    value: string,
    label: string,
    note: string,
    tone?: string,
  ) => (
    <button
      aria-expanded={open === key}
      onClick={() => setOpen(open === key ? "" : key)}
      style={tone ? ({ "--tone": tone } as React.CSSProperties) : undefined}
    >
      <b>{value}</b>
      <span>{label}</span>
      <small>{note}</small>
      <em>{open === key ? "Hide" : "Show how"}</em>
    </button>
  );
  return (
    <section className="numbers" aria-label="Three measures">
      <div className="bench-tiles">
        {tile(
          "risk",
          says.risk.value,
          "Project risk, of 100",
          says.risk.note +
            (whole && past.length > 1 ? " · before: " + past.at(-2) : ""),
          TONES[risk.level],
        )}
        {tile(
          "reach",
          says.reach.value,
          "Files it could affect",
          says.reach.note,
        )}
        {tile("file", says.file.value, "Highest impact score", says.file.note)}
      </div>
      {risk.provisional && !sure && (
        <p className="provisional">
          <b>The risk is provisional.</b> {risk.provisional}.
        </p>
      )}
      {whole && past.length > 1 && (
        <p className="past">
          Risk as you edited:{" "}
          {past.map((n, i) => (
            <React.Fragment key={i}>
              {i > 0 && " → "}
              {i === past.length - 1 ? <b>{n}</b> : n}
            </React.Fragment>
          ))}
        </p>
      )}
      {open === "risk" && (
        <div className="how">
          <p>
            <b>{risk.says}.</b> The risk is how likely the edit changes a
            result, times how far a mistake there spreads. Nobody hands out
            points: both come from code that we ran.
          </p>
          <Answers answers={risk.answers ?? []} />
          {(risk.notes?.length ?? 0) > 0 && (
            <ul>
              {risk.notes!.map((n) => (
                <li key={n}>{n}.</li>
              ))}
            </ul>
          )}
          <p className="fine">
            High starts at 50 and Medium at 33. What is known to be broken is
            100, and harm that stays after the repair counts one level more.
            Trust shows the trials.
          </p>
        </div>
      )}
      {open === "risk" && risk.provisional && sure && (
        <p className="provisional">{risk.provisional}.</p>
      )}
      {open === "reach" && sure && (
        <div className="how">
          <p>
            CodeAtlas read {reach.total} files. A file cannot load while one
            that it loads has a syntax error, and neither can the files that
            load it. They are listed below with the line that loads the other.
            What the edit itself changes is counted when {unread} is repaired.
          </p>
        </div>
      )}
      {open === "reach" && !sure && none && (
        <div className="how">
          <p>
            CodeAtlas read {reach.total} files. How many of them use what you
            edited is not known while {unread} cannot be read. That is not the
            same as none.
          </p>
        </div>
      )}
      {open === "reach" && !sure && !none && (
        <div className="how">
          {!whole && (
            <p>
              <b>Only the edits to {read} are counted.</b> {unread} cannot be
              read, so there can be more.
            </p>
          )}
          <p>
            Files with code that uses the edited code, directly or through other
            code, out of the {reach.total} files that CodeAtlas read.
          </p>
          <ul>
            <li>
              {plural(reach.downstream, "file")} that you did not edit,{" "}
              {reach.tests} of them tests
            </li>
            {!!reach.certain && (
              <li>
                {reach.certain} of these{" "}
                {reach.certain === 1 ? "breaks" : "break"} for certain:{" "}
                {reach.certain === 1 ? "it" : "they"} cannot load, or a line
                there uses what is gone. The others are linked with the edit
                through other code, and may go on working
              </li>
            )}
            <li>
              {plural(reach.edited, "file")} edited so that it matters. Together
              that is {reach.percent}% of the project
            </li>
            <li>
              {plural(reach.importers, "more file")} only import an edited file.
              They are listed below, but not counted.
            </li>
          </ul>
        </div>
      )}
      {open === "file" && (
        <div className="how">
          <p>
            For each file: how strong the edit is × 70% for each step after the
            first × how much that kind of link passes on × how certain the links
            are. Open a file below to see its numbers.
          </p>
        </div>
      )}
      <p className="fine">
        Estimates made by a fixed rule, not probabilities. They have not been
        compared with what past changes really broke.
      </p>
    </section>
  );
}

/** The short version, and who wrote it. */
function InShort({
  a,
  go,
  model,
  told,
  asking,
  ask,
}: {
  a: Analysis;
  go: Go;
  /** The language model that is set up, if any. */
  model: string;
  told?: Schemas["Explanation"];
  asking: boolean;
  ask: () => void;
}) {
  // Agreeing to one model does not cover another that takes over from it.
  const [agreedTo, agree] = React.useState("");
  const agreed = !!model && agreedTo === model;
  const [whole, showWhole] = React.useState(false);
  const shown = told ?? a.explanation;
  const claims = whole ? shown.claims : shown.claims.slice(0, 3);
  return (
    <section>
      <h3>
        In short{" "}
        <i className="tag">
          {shown.mode === "model"
            ? "Written by " + shown.model
            : "Written offline, without AI"}
        </i>
      </h3>
      <ul className="claims">
        {claims.map((c, i) => (
          <li key={i}>
            {c.text}{" "}
            {c.places
              ?.filter((p) => p.path)
              .slice(0, 5)
              .map((p, n) => (
                <button
                  key={n}
                  className="cite"
                  title={p.path + ":" + p.line}
                  onClick={() => go(p.path!, p.line || 1)}
                >
                  {p.path!.split("/").pop()}:{p.line}
                </button>
              ))}
          </li>
        ))}
      </ul>
      {claims.length < shown.claims.length && (
        <button className="where" onClick={() => showWhole(true)}>
          {shown.claims.length - claims.length} more
        </button>
      )}
      {told?.note && <p className="fine">{told.note}</p>}
      {model && a.measured === "none" ? null : model ? (
        <div className="consent">
          <label>
            <input
              type="checkbox"
              checked={agreed}
              onChange={(e) => agree(e.target.checked ? model : "")}
            />
            <span>
              Send the findings above, with up to 24 lines of this code, to{" "}
              <b>{model}</b> to have them explained
            </span>
          </label>
          <button disabled={!agreed || asking} onClick={ask}>
            {asking ? "Asking…" : "Explain with AI"}
          </button>
        </div>
      ) : (
        <p className="fine">
          No AI model is set up here, so none is asked and no code leaves
          CodeAtlas. The analysis is the same without one.
        </p>
      )}
      <OfferCopilot />
    </section>
  );
}

/** What something is called, and in which file that is. */
const inFile = (path?: string) => (path ? " in " + path.split("/").pop() : "");
/** Where the work enters that reaches this code. */
const entrance = (hops?: Hop[]) => hops?.at(-1)?.target.name ?? "";

/** The way from the edited code through the code that uses it to where work enters. */
function WayIn({ hops, go, open }: { hops?: Hop[]; go: Go; open: boolean }) {
  if (!hops?.length) return null;
  return (
    <details open={open}>
      <summary>
        Way to <b>{entrance(hops)}</b>, {plural(hops.length, "step")}
      </summary>
      <Trace hops={hops} go={go} />
    </details>
  );
}

/** Uses that no longer fit, that cannot be judged now, and that were repaired. */
function Mismatches({
  a,
  before,
  go,
}: {
  a: Analysis;
  before: Set<string>;
  go: Go;
}) {
  const [all, showAll] = React.useState(false);
  const { breaks, unsettled, resolved } = a;
  const open = all ? breaks : breaks.slice(0, 5);
  const { title, says } = fits(a);
  const { whole, none, sure, read, unread } = scope(a);
  return (
    <>
      {(breaks.length > 0 || !none || !sure) && (
        <section aria-label="Findings">
          <h3>
            {breaks.length ? `Does not fit any more (${breaks.length})` : title}
          </h3>
          {!breaks.length ? (
            <p>{says}</p>
          ) : (
            !whole && (
              <p>
                Found through the edits to {read}. Calls to and from {unread}{" "}
                were not checked.
              </p>
            )
          )}
          <ul className="findings">
            {open.map((b, i) => (
              <li key={b.id} className="bad">
                <b>
                  {b.by}
                  {inFile(b.path)}
                  {!before.has(b.id) && <i className="tag new">New</i>}
                  {!b.sure && <i className="tag">Likely, not certain</i>}
                </b>
                <p>{b.text}.</p>
                <Evidence of={b.was} says={b.asks + " was"} go={go} />
                <Evidence of={b.now} says="is now" go={go} />
                <Evidence
                  of={{
                    version: b.version!,
                    path: b.path,
                    line: b.line,
                    text: b.snippet!,
                  }}
                  says="used here"
                  go={go}
                />
                <button
                  className="primary"
                  onClick={() => go(b.path, b.line, b.version)}
                >
                  Open {b.path.split("/").pop()}:{b.line}
                </button>
                <WayIn hops={b.trace} go={go} open={i === 0} />
              </li>
            ))}
          </ul>
          {open.length < breaks.length && (
            <button onClick={() => showAll(true)}>
              Show all {breaks.length}
            </button>
          )}
        </section>
      )}
      {unsettled.length > 0 && (
        <section aria-label="Not decided">
          <h3>Cannot be decided now ({unsettled.length})</h3>
          <ul className="findings">
            {unsettled.map((u) => (
              <li key={u.id} className="unsure">
                <b>
                  {u.by} → {u.asks}
                </b>
                <p>{u.text}.</p>
                <Where path={u.path!} line={u.line!} go={go} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {resolved.length > 0 && (
        <section aria-label="Resolved">
          <h3>Resolved ({resolved.length})</h3>
          <ul className="findings">
            {resolved.map((r, i) => (
              <li key={r.id} className="good">
                <b>
                  {r.by} → {r.asks}
                  <i className="tag">Checked again</i>
                </b>
                <p>{r.text}.</p>
                <Evidence of={r.was} says="did not fit" go={go} />
                <Evidence of={r.now} says="repaired by" go={go} />
                {r.still && (
                  <p>
                    <b>Still worth a review.</b> {r.still}.
                  </p>
                )}
                <WayIn
                  hops={r.trace}
                  go={go}
                  open={i === 0 && !breaks.length}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** The edited files, and what changed in each. */
function Edited({ a, go }: { a: Analysis; go: Go }) {
  return (
    <section aria-label="Edited files">
      <h3>You edited {plural(a.edits.length, "file")}</h3>
      <ul className="plain">
        {a.edits.map((e) => {
          const mine = a.changes.filter((c) => c.path === e.path);
          return (
            <li key={e.path}>
              <b>{e.path}</b>{" "}
              <span className="counts">
                <ins>+{e.added}</ins> <del>−{e.removed}</del>
              </span>
              {!mine.length && (
                <small>
                  {e.problem
                    ? "Cannot be read as it is now"
                    : "Only comments, layout or unused imports. Nothing that runs"}
                </small>
              )}
              {mine.map((c) => (
                <div key={c.id + c.status}>
                  <i className="tag">{c.status}</i>{" "}
                  {c.was_name ? c.was_name + " → " + c.name : c.name}{" "}
                  <Where
                    path={c.path}
                    line={c.line}
                    version={c.version}
                    go={go}
                  />
                  {c.aspects?.map((x, i) => (
                    <small key={i}>{x.text}</small>
                  ))}
                </div>
              ))}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Files that import something that is gone. In Python nothing in them runs any more. */
function Unloaded({ a, go }: { a: Analysis; go: Go }) {
  const [all, showAll] = React.useState(false);
  const dead = a.unloaded ?? [];
  const held = atOnce(dead).length;
  if (!dead.length) return null;
  return (
    <section aria-label="Cannot load any more">
      <h3>
        {held ? `Cannot load any more (${held})` : "Fails when it is needed"}
      </h3>
      <p>
        Python stops where it needs something that is not there while it loads a
        file.{" "}
        {held > 0 &&
          `So nothing in ${held === 1 ? "this file" : "these files"} runs, also what has nothing to do with your edit. `}
        {held < dead.length &&
          `${plural(dead.length - held, "file")} with such an import inside a function ${dead.length - held === 1 ? "loads, and fails" : "load, and fail"} when that function runs.`}
      </p>
      <ul className="findings">
        {(all ? dead : dead.slice(0, 6)).map((h) => (
          <li key={h.path} className={h.late ? "unsure" : "bad"}>
            <b>{h.path}</b>
            {h.role === "test" && <i className="tag">Test</i>}
            <Evidence
              of={{
                version: a.covers?.includes(h.path) ? "draft" : "original",
                path: h.path,
                line: h.line,
                text: h.text ?? "",
              }}
              says={
                (h.why || `needs ${base(h.loads)}`) +
                (h.late ? ", only when it gets to this line" : "")
              }
              go={go}
            />
          </li>
        ))}
      </ul>
      {!all && dead.length > 6 && (
        <button onClick={() => showAll(true)}>Show all {dead.length}</button>
      )}
    </section>
  );
}

/** What cannot run while an edited file has a syntax error, and how to repair that
 *  without a model. */
function Stopped({
  a,
  go,
  use,
}: {
  a: Analysis;
  go: Go;
  use: (r: Repair) => void;
}) {
  const [all, showAll] = React.useState(false);
  const { sure, unread } = scope(a);
  const held = a.stopped ?? [];
  if (!sure) return null;
  return (
    <>
      {a.way_back && (
        <section aria-label="Repair without AI">
          <h3>Repair without AI</h3>
          <ul className="findings">
            <Corrected
              of={a.way_back}
              label="Parsed"
              main={false}
              act="Put these lines back"
              folded
              use={use}
              go={go}
            />
          </ul>
        </section>
      )}
      <section aria-label="Cannot load">
        <h3>
          {held.length
            ? `Cannot load until it is repaired (${atOnce(held).length})`
            : `No other file loads ${unread}`}
        </h3>
        <ul className="findings">
          {(all ? held : held.slice(0, 6)).map((h) => (
            <li key={h.path} className={h.late ? "unsure" : "bad"}>
              <b>{h.path}</b>
              {h.role === "test" && <i className="tag">Test</i>}
              <Evidence
                of={{
                  version: "draft",
                  path: h.path,
                  line: h.line,
                  text: h.text ?? "",
                }}
                says={
                  (h.steps > 1 ? `needs ${base(h.loads)}` : "loads it") +
                  (h.late ? ", only when it gets to this line" : "")
                }
                go={go}
              />
            </li>
          ))}
        </ul>
        {!all && held.length > 6 && (
          <button onClick={() => showAll(true)}>Show all {held.length}</button>
        )}
      </section>
    </>
  );
}

/** What the edited code had to do with before its file could no longer be read. */
function LastReadable({ a, go }: { a: Analysis; go: Go }) {
  const { files, tests, test_count } = a.last_readable!;
  const { sure, unread } = scope(a);
  if (!files.length && !test_count) return null;
  return (
    <section aria-label="Uses of the edited code" className="last-readable">
      <h3>
        What uses the code you edited{" "}
        <i className="tag">Before the {sure ? "syntax error" : "edit"}</i>
      </h3>
      <p>
        From the version in which {unread} could still be read. The AI’s repair
        is checked against these uses.
      </p>
      {files.length > 0 && (
        <ul className="plain">
          {files.slice(0, 8).map((f) => (
            <li key={f.path}>
              <button
                className="where"
                onClick={() =>
                  go(
                    f.trace.at(-1)?.path || f.path,
                    f.trace.at(-1)?.line || 1,
                    "original",
                  )
                }
              >
                {f.path}
                {f.trace.at(-1)?.line ? ":" + f.trace.at(-1)!.line : ""}
              </button>{" "}
              <small>{f.why}</small>
            </li>
          ))}
        </ul>
      )}
      {files.length > 8 && (
        <p className="fine">And {files.length - 8} more files.</p>
      )}
      {test_count > 0 && (
        <>
          <h4>Tests to run once it is repaired ({test_count})</h4>
          <ul className="plain">
            {tests.map(({ place }) => (
              <li key={place.id}>
                <button
                  className="where"
                  onClick={() => go(place.path!, place.line || 1, "original")}
                >
                  {place.name}
                </button>{" "}
                <small>{base(place.path!)}</small>
              </li>
            ))}
          </ul>
          {test_count > tests.length && (
            <p className="fine">And {test_count - tests.length} more.</p>
          )}
        </>
      )}
    </section>
  );
}

export default function Findings({
  a,
  before,
  past,
  chosen,
  choose,
  go,
  use,
  ...short
}: {
  a: Analysis;
  /** The mismatches that were known before this answer. */
  before: Set<string>;
  /** Risk scores of the edits before this one. */
  past: number[];
  chosen: string;
  choose: (path: string) => void;
  go: Go;
  /** Puts corrected code into the editor. */
  use: (r: Repair) => void;
  model: string;
  told?: Schemas["Explanation"];
  asking: boolean;
  ask: () => void;
}) {
  const [all, showAll] = React.useState(false);
  const files = all ? a.files : a.files.slice(0, 25);
  const tests = a.tests.slice(0, 8);
  const quiet = a.edits.every((e) => e.quiet) && !a.breaks.length;
  const { whole, none, sure, read, unread } = scope(a);
  // A syntax error is said at the top. Here it would only be said again.
  const unknowns = a.unknowns.filter((u) => !(sure && u.kind === "syntax"));
  const stops = sure && none;
  const { stuck } = entrances(a);
  const bad = isBroken(a, a.syntax);
  const failing = tests.filter((t) => t.fails).length;
  return (
    <>
      {!a.complete && !a.edits.some((e) => e.problem) && (
        <p className="bench-alert soft">
          <Icon name="alert" size={16} />
          <span>
            <b>This is not the whole story.</b> See “Not known” below for what
            could not be checked.
          </span>
        </p>
      )}
      <Edited a={a} go={go} />
      <Stopped a={a} go={go} use={use} />
      <Unloaded a={a} go={go} />
      <Mismatches a={a} before={before} go={go} />
      <Numbers a={a} past={past} />
      {a.workflows.length > 0 && (
        <section>
          <h3>Where users could notice ({a.workflows.length})</h3>
          {stuck.length > 0 && stuck.length < a.workflows.length && (
            <p>
              {stuck.length} cannot start. The other{" "}
              {a.workflows.length - stuck.length} lead to the edited code, and
              only fail if they get to a line that is broken.
            </p>
          )}
          <ul className="flows">
            {a.workflows.slice(0, 20).map((w) => (
              <li key={w.entry.id}>
                <details>
                  <summary>
                    <i className="tag">{w.label}</i> <b>{w.entry.name}</b>{" "}
                    <small>
                      {w.changed
                        ? w.broken
                          ? "removed"
                          : "edited itself"
                        : w.unloaded
                          ? `does not start, as ${base(w.unloaded)} cannot load`
                          : (w.broken ? "may fail, " : "") + w.estimate + "%"}
                    </small>
                  </summary>
                  {w.trace.length ? (
                    <Trace hops={w.trace} go={go} />
                  ) : (
                    <Where path={w.entry.path!} line={w.entry.line!} go={go} />
                  )}
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!stops && (
        <section>
          <h3>
            {none
              ? "Affected files: unknown"
              : `Affected files (${a.files.length}${whole ? "" : " so far"})`}
          </h3>
          {!whole ? (
            <p>
              {none
                ? `Which files use what you edited is not known while ${unread} cannot be read.`
                : `These follow from the edits to ${read} only. What ${unread} affects is not known.`}
            </p>
          ) : (
            !a.files.length && (
              <p>
                {quiet
                  ? "None. This edit changes nothing that runs."
                  : "No other file was found that uses what you edited."}
              </p>
            )
          )}
          <ol className="affected-list">
            {files.map((f) => (
              <AffectedFile
                key={f.path}
                file={f}
                open={chosen === f.path}
                choose={() => choose(chosen === f.path ? "" : f.path)}
                go={go}
              />
            ))}
          </ol>
          {files.length < a.files.length && (
            <button onClick={() => showAll(true)}>
              Show all {a.files.length} files
            </button>
          )}
          {a.importers.length > 0 && (
            <details>
              <summary>
                {plural(a.importers.length, "file")} only import an edited file
              </summary>
              <ul className="plain">
                {a.importers.map((f) => (
                  <li key={f.path}>
                    {f.why}.{" "}
                    <Where
                      path={f.trace[0].path || f.path}
                      line={f.trace[0].line!}
                      go={go}
                    />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
      {!stops && (
        <section>
          <h3>Tests to run first</h3>
          {tests.length ? (
            <ol className="run-first">
              {tests.map(({ place, trace, fails, guess }) => (
                <li key={place.id}>
                  <details>
                    <summary>
                      {place.name}
                      {fails && <i className="tag bad">Fails for certain</i>}
                      {guess && <i className="tag">A guess</i>}
                    </summary>
                    {(fails || guess) && <p>{fails || guess}.</p>}
                    <Trace hops={trace} go={go} />
                  </details>
                </li>
              ))}
            </ol>
          ) : (
            <p>{untested(a, quiet)}</p>
          )}
          {failing > 0 && failing < tests.length && (
            <p className="fine">
              Only the first {failing > 1 ? `${failing} fail` : "one fails"} for
              certain. The others have a way to the edited code, and may pass
              all the same.
            </p>
          )}
          {tests.length > 0 && a.report.test_count > tests.length && (
            <p className="fine">
              {a.report.test_count - tests.length} more reach it.
            </p>
          )}
          {/* While something is broken, that is what to see to. */}
          {!quiet &&
            !none &&
            !bad &&
            a.report.checks.some((c) => c.missing) && (
              <>
                <h4>No test was found for</h4>
                <ul className="plain">
                  {a.report.checks
                    .filter((c) => c.missing)
                    .slice(0, 4)
                    .map((c) => (
                      <li key={c.title}>
                        {c.title} <Where path={c.path} line={c.line} go={go} />
                      </li>
                    ))}
                </ul>
                <p className="fine">
                  The map does not know every way from a test to the code, so
                  one may exist.
                </p>
              </>
            )}
        </section>
      )}
      {a.last_readable && <LastReadable a={a} go={go} />}
      <InShort a={a} go={go} {...short} />
      {!(stops && !unknowns.length) && (
        <section className="unknown">
          <h3>Not known ({unknowns.length})</h3>
          <ul className="plain">
            {unknowns.slice(0, 12).map((u, i) => (
              <li key={i}>
                {u.text}. <Where path={u.path!} line={u.line!} go={go} />
              </li>
            ))}
          </ul>
          {unknowns.length > 12 && (
            <p className="fine">And {unknowns.length - 12} more like these.</p>
          )}
          <p className="fine">
            {unknowns.length
              ? "Something missing here is not a sign that all is well."
              : "Every use of the edited code was checked."}{" "}
            Reading code cannot see names made up while it runs, settings
            outside the project, or whether a result is right.
          </p>
        </section>
      )}
    </>
  );
}
