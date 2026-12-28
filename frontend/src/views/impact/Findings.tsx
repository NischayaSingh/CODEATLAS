import React from "react";
import type { components } from "../../api/schema";
import { OfferCopilot } from "../../components/Account";
import { Icon } from "../../components/Icons";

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
  broken: ["Broken", "It uses the edited code in a way that no longer works"],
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
  const top = a.files[0];
  const { reach, risk } = a;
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
          String(risk.score),
          "Project risk, of 100",
          (risk.level === "None" ? "No effect found" : risk.level) +
            (past.length > 1 ? " · before: " + past.at(-2) : ""),
          TONES[risk.level],
        )}
        {tile(
          "reach",
          `${reach.downstream} of ${reach.total}`,
          "Files it could affect",
          `${plural(reach.edited, "edited file")}, counted apart`,
        )}
        {tile(
          "file",
          top ? top.estimate + "%" : "–",
          "Highest impact score",
          top ? top.path.split("/").pop()! : "No other file affected",
        )}
      </div>
      {past.length > 1 && (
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
            How soon this deserves a careful look: six parts that add up. It is
            not the chance that something goes wrong.
          </p>
          <table className="factors">
            <tbody>
              {risk.parts.map((p) => (
                <tr key={p.name}>
                  <th scope="row">{p.name}</th>
                  <td>
                    {p.points}/{p.most}
                  </td>
                  <td>{p.why}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open === "reach" && (
        <div className="how">
          <p>
            Files with code that uses the edited code, directly or through other
            code, out of the {reach.total} files that CodeAtlas read.
          </p>
          <ul>
            <li>
              {plural(reach.downstream, "file")} that you did not edit,{" "}
              {reach.tests} of them tests
            </li>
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
      {model ? (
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
  return (
    <>
      <section aria-label="Findings">
        <h3>
          {breaks.length
            ? `Does not fit any more (${breaks.length})`
            : "Nothing was found that no longer fits"}
        </h3>
        {!breaks.length && (
          <p>
            {unsettled.length || !a.complete
              ? "But not everything could be checked, see below."
              : "Every call to the edited code that could be checked still fits."}
          </p>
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

export default function Findings({
  a,
  before,
  past,
  chosen,
  choose,
  go,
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
  model: string;
  told?: Schemas["Explanation"];
  asking: boolean;
  ask: () => void;
}) {
  const [all, showAll] = React.useState(false);
  const files = all ? a.files : a.files.slice(0, 25);
  const tests = a.tests.slice(0, 8);
  const quiet = a.edits.every((e) => e.quiet) && !a.breaks.length;
  return (
    <>
      {a.edits
        .filter((e) => e.problem)
        .map((e) => (
          <p className="bench-alert" role="alert" key={e.path}>
            <Icon name="alert" size={16} />
            <span>
              <b>{e.path} cannot be read.</b> {e.problem}, line {e.problem_line}
              . What this edit breaks is not known until that is repaired.{" "}
              <button
                className="where"
                onClick={() => go(e.path, e.problem_line!)}
              >
                Show it
              </button>
            </span>
          </p>
        ))}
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
      <Mismatches a={a} before={before} go={go} />
      <Numbers a={a} past={past} />
      {a.workflows.length > 0 && (
        <section>
          <h3>Where users could notice ({a.workflows.length})</h3>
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
                        : (w.broken ? "would fail, " : "") + w.estimate + "%"}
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
      <section>
        <h3>Affected files ({a.files.length})</h3>
        {!a.files.length && (
          <p>
            {quiet
              ? "None. This edit changes nothing that runs."
              : "No other file was found that uses what you edited."}
          </p>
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
      <section>
        <h3>Tests to run first</h3>
        {tests.length ? (
          <ol className="run-first">
            {tests.map(({ place, trace }) => (
              <li key={place.id}>
                <details>
                  <summary>{place.name}</summary>
                  <Trace hops={trace} go={go} />
                </details>
              </li>
            ))}
          </ol>
        ) : (
          <p>
            {quiet
              ? "None needed for this edit."
              : "No existing test reaches this edit."}
          </p>
        )}
        {a.report.test_count > tests.length && (
          <p className="fine">
            {a.report.test_count - tests.length} more reach it.
          </p>
        )}
        {!quiet && a.report.checks.some((c) => c.missing) && (
          <>
            <h4>Worth writing</h4>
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
          </>
        )}
      </section>
      <InShort a={a} go={go} {...short} />
      <section className="unknown">
        <h3>Not known ({a.unknowns.length})</h3>
        <ul className="plain">
          {a.unknowns.slice(0, 12).map((u, i) => (
            <li key={i}>
              {u.text}. <Where path={u.path!} line={u.line!} go={go} />
            </li>
          ))}
        </ul>
        {a.unknowns.length > 12 && (
          <p className="fine">And {a.unknowns.length - 12} more like these.</p>
        )}
        <p className="fine">
          {a.unknowns.length
            ? "Something missing here is not a sign that all is well."
            : "Nothing on the way was left unchecked."}{" "}
          Reading code cannot see names made up while it runs, settings outside
          the project, or whether a result is right.
        </p>
      </section>
    </>
  );
}
