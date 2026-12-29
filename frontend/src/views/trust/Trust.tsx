import React, { useState, useEffect } from "react";
import { api } from "../../lib/client";
import type { components } from "../../api/schema";
import "./trust.css";
type S = components["schemas"];

const languages: Record<string, string> = {
  py_golden: "Python",
  cobol_golden: "COBOL",
  java_golden: "Java",
  ts_golden: "TypeScript and JavaScript",
  sol_golden: "Solidity",
  fortran_golden: "FORTRAN",
};
const groups = [
  [
    "proven",
    "Proven from source",
    "Followed to its target by name, import, inheritance or declared type.",
  ],
  [
    "inferred",
    "Inferred",
    "Matched by a rule that can be wrong. Shown with lower confidence.",
  ],
  [
    "outside",
    "Leads outside this code",
    "Into a library, the language itself, or a member inherited from a library.",
  ],
  [
    "unknown",
    "Target not known",
    "Nothing in the source says what it is, such as a value with no declared type.",
  ],
] as const;
/** 240 of 241 is not 100%: only what never went wrong gets that. */
const percent = (v: number) =>
  (v < 1 ? Math.min(99, Math.round(v * 100)) : 100) + "%";

const ways: Record<string, [string, string]> = {
  codeatlas: ["CodeAtlas", "The tests its change report lists, in its order"],
  folder: ["By folder", "Every test in the folder that matches the change"],
  "file name": ["By file name", "Test files named after a changed file"],
};

function Share({ value }: { value: number | null | undefined }) {
  if (value == null) return <td className="score none">cannot be told</td>;
  return (
    <td className="score">
      <b>{percent(value)}</b>
      <i aria-hidden="true">
        <span style={{ width: value * 100 + "%" }} />
      </i>
    </td>
  );
}

/** How often the links are right, judged by somebody else's answers. */
function Measured({ trust }: { trust: S["Trust"] }) {
  return (
    <section className="trust-block">
      <h2>How often it is right</h2>
      <p className="trust-note">
        Scored on code we did not write, against answers we did not write.{" "}
        <b>Drawn links that are right</b> is precision.{" "}
        <b>Real links that are found</b> is recall: the rest are missing from
        the map, so a small impact is not proof that nothing else is affected.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Language</th>
              <th>Drawn links that are right</th>
              <th>Real links that are found</th>
              <th>Measured on</th>
            </tr>
          </thead>
          <tbody>
            {trust.measured.map((m) => (
              <tr key={m.language}>
                <th scope="row">{m.language}</th>
                <Share value={m.precision} />
                <Share value={m.recall} />
                <td>
                  {m.sample}, {m.checked.toLocaleString()} links
                  <small>
                    Answers from {m.marked_by}.
                    {!m.unseen &&
                      " The rules were improved using these programs, so a new one may score lower."}{" "}
                    {m.note}
                  </small>
                </td>
              </tr>
            ))}
            {trust.unmeasured.map((language) => (
              <tr key={language}>
                <th scope="row">{language}</th>
                <td className="score none" colSpan={2}>
                  Not measured
                </td>
                <td>
                  <small>
                    We found no published answers to check it against. Only our
                    own small check below covers it.
                  </small>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Whether the suggested tests would have caught real faults. */
function Choosing({ found }: { found: S["Choosing"] }) {
  return (
    <section className="trust-block">
      <h2>Do the suggested tests catch real faults?</h2>
      <p className="trust-note">
        We took {found.pulls} merged pull requests from {found.projects.length}{" "}
        open-source Python projects, undid each fix, and ran every test to see
        which ones fail. Then we compared three ways of choosing what to run.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Way of choosing</th>
              <th>First five include a failing test</th>
              <th>Failing tests chosen</th>
              <th>Tests chosen</th>
              <th>Chose no failing test</th>
            </tr>
          </thead>
          <tbody>
            {found.ways.map((w) => (
              <tr key={w.name}>
                <th scope="row">
                  {ways[w.name]?.[0] ?? w.name}
                  <small>{ways[w.name]?.[1]}</small>
                </th>
                <Share value={w.top_five} />
                <Share value={w.caught} />
                <td>
                  {Math.round(w.tests)}
                  <small>{percent(w.share)} of the suite, typically</small>
                </td>
                <td>
                  {w.nothing_caught} of {found.pulls}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="trust-note after">
        The other two ways have no order, so their first column is the chance
        that five tests picked at random from their choice include a failing
        one. Most of these projects keep their tests in one folder, so choosing
        by folder means running nearly all of them. Projects:{" "}
        {found.projects.map((p) => p.split("/")[1]).join(", ")}.
      </p>
    </section>
  );
}

const PROJECTS: Record<string, [string, string]> = {
  networkx: [
    "networkx, a graph library",
    "Kept back: no answer about it was read before the question was final.",
  ],
  codeatlas: [
    "CodeAtlas itself, in Python and TypeScript",
    "Kept back in the same way. Answers about other edits to it were read before.",
  ],
  sqlalchemy: [
    "SQLAlchemy, a database library",
    "Kept back: the question was final before it was asked about this.",
  ],
  pygments: [
    "Pygments, a syntax highlighter",
    "Kept back: the question was final before it was asked about this.",
  ],
  hub: [
    "The Hugging Face Hub client",
    "Kept back: the question was final before it was asked about this.",
  ],
  shop: [
    "The sample shop",
    "Its answers were read while the question to the model was improved.",
  ],
  lending: [
    "A lending desk",
    "Kept back: no answer about it was read before the question was final.",
  ],
};

function Counted({
  n,
  of,
  none = "says nothing",
  range = false,
  note,
}: {
  n?: number | null;
  of?: number | null;
  none?: string;
  /** Whether to say how far a sample of this size can be off. */
  range?: boolean;
  /** Why it is so low. */
  note?: string;
}) {
  if (n == null || !of) return <td className="score none">{none}</td>;
  return (
    <td className="score">
      <b>{percent(n / of)}</b>{" "}
      <small>
        {n} of {of}
        {range && `, ${likely(n, of)}`}
      </small>
      <i aria-hidden="true">
        <span style={{ width: (100 * n) / of + "%" }} />
      </i>
      {note && <small>{note}</small>}
    </td>
  );
}

/** Where the true share lies, 19 times out of 20 (Wilson). A few edits cannot say more. */
function likely(n: number, of: number) {
  const z = 1.96;
  const p = n / of;
  const mid = (p + (z * z) / (2 * of)) / (1 + (z * z) / of);
  const off =
    (z * Math.sqrt((p * (1 - p)) / of + (z * z) / (4 * of * of))) /
    (1 + (z * z) / of);
  return `likely ${Math.round(100 * Math.max(0, mid - off))} to ${percent(Math.min(1, mid + off))}`;
}

/** What each question means, and what to know about the static analysis there. */
const ASKED: Record<string, [string, string, string?]> = {
  "Sees that something changes": [
    "Notices an edit that changes a result",
    "The edit really changed what comes out",
  ],
  "Sees that nothing changes": [
    "Recognises a harmless edit",
    "The code was written in another way, and the same comes out",
    "It cannot follow values, so it warns to be safe. Go by the AI here.",
  ],
  "Names an input, and what happens before and after": [
    "Names an input, and what happens before and after",
    "Such as “an order of exactly 5000 was taken, and is refused now”",
    "Only the AI answers this",
  ],
  "Names each affected place, and no other": [
    "Names each affected place, and no other",
    "One too many or too few counts as wrong",
  ],
};

const KINDS: Record<string, string> = {
  broken: "Something no longer fits, such as a deleted function that is called",
  behaviour: "Everything still fits, and a result may change",
};

/** The AI and the fixed rules, about edits that were run to see what they do. */
function AboutEdits({ found }: { found: S["Track"] }) {
  const answers = found.groups.reduce((n, g) => n + g.answers, 0);
  const waiting = found.groups.filter((g) => !g.answers);
  const older = found.groups.filter((g) => g.answers && !g.current);
  const name = (g: S["Group"]) => PROJECTS[g.project]?.[0] ?? g.project;
  const sum = (all: number[]) => all.reduce((n, x) => n + x, 0);
  const parts = [true, false]
    .map((large) => found.groups.filter((g) => !!g.large === large))
    .filter((all) => all.length);
  const head = (
    <thead>
      <tr>
        <th>Got it right</th>
        <th>AI</th>
        <th>Static analysis</th>
      </tr>
    </thead>
  );
  const row = (s: S["Score"], range = false) => (
    <tr key={s.asks}>
      <th scope="row">
        {ASKED[s.asks]?.[0] ?? s.asks}
        <small>{ASKED[s.asks]?.[1]}</small>
      </th>
      <Counted n={s.model} of={s.model_of} none="not asked yet" range={range} />
      <Counted
        n={s.rules}
        of={s.rules_of}
        range={range}
        none={ASKED[s.asks]?.[2]}
        note={ASKED[s.asks]?.[2]}
      />
    </tr>
  );
  return (
    <section className="trust-block" id="trust-ai">
      <h2>How often is the AI right about an edit?</h2>
      <p className="trust-note">
        We made {found.edits.length} edits to {found.groups.length} projects,
        and ran the original and the edited code on the same inputs. So what
        each edit does is known. Then we asked the AI {answers} times what it
        does, and compared its answers and those of the static analysis with
        what running it had shown. Neither saw the other’s answer.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          {head}
          {parts.map((all) => (
            <tbody key={String(all[0].large)}>
              <tr>
                <th scope="colgroup" colSpan={3} className="side">
                  {all[0].large
                    ? `${all.length} large real projects together`
                    : `${all.length} small projects that we wrote`}
                  , {sum(all.map((g) => g.files)).toLocaleString()} files,{" "}
                  {sum(all.map((g) => g.edits))} edits.{" "}
                  <small>{all.map(name).join("; ")}.</small>
                </th>
              </tr>
              {all[0].scores.map((s, i) => {
                const of = (k: "model" | "model_of" | "rules" | "rules_of") =>
                  sum(all.map((g) => g.scores[i][k] ?? 0));
                return row(
                  {
                    asks: s.asks,
                    model: of("model"),
                    model_of: of("model_of"),
                    rules: s.rules == null ? null : of("rules"),
                    rules_of: s.rules == null ? null : of("rules_of"),
                  },
                  !!all[0].large,
                );
              })}
            </tbody>
          ))}
        </table>
      </div>
      <p className="trust-note after">
        The large projects tell more about yours. The second line of a figure
        says where the true share likely lies, as {found.edits.length} edits are
        a sample. The static analysis finds every edit that changes something,
        and also warns about most of those that change nothing: it cannot follow
        values. The AI can, and is wrong now and then.
      </p>
      {!!found.kinds?.length && (
        <>
          <h3>Which one to go by</h3>
          <p className="trust-note">
            AI Impact names the one to go by for each edit. It rests on these
            figures from the large projects, and on the deletions below.
          </p>
          <div className="trust-scroll">
            <table className="trust-table">
              {head}
              {found.kinds.map((k) => (
                <tbody key={k.kind}>
                  <tr>
                    <th scope="colgroup" colSpan={3} className="side">
                      {KINDS[k.kind] ?? k.kind}, {k.edits} edits.
                    </th>
                  </tr>
                  {k.scores.map((s) => row(s))}
                </tbody>
              ))}
            </table>
          </div>
        </>
      )}
      <p className="trust-note after">
        Its limits: the AI was {found.model} ({found.answered_by}), last asked
        on {found.measured_on}. Other models were not measured. The question to
        it was final before any answer about these edits to large projects was
        read. Some rules of the static analysis were improved with these edits
        in view, so in another project it may score lower.
        {waiting.length > 0 &&
          ` The AI has no score for ${waiting.map(name).join(" and ")} yet.`}
        {older.length > 0 &&
          ` The question to the AI was improved after it was asked about ${older.map((g) => name(g).toLowerCase()).join(" and ")}, so those figures are from before.`}
      </p>
      <details>
        <summary>Each project by itself</summary>
        <div className="trust-scroll">
          <table className="trust-table">
            {head}
            {found.groups.map((g) => (
              <tbody key={g.project}>
                <tr>
                  <th scope="colgroup" colSpan={3} className="side">
                    {name(g)}, {g.files} files, {g.edits} edits.{" "}
                    <small>{PROJECTS[g.project]?.[1]}</small>
                  </th>
                </tr>
                {g.scores.map((s) => row(s))}
              </tbody>
            ))}
          </table>
        </div>
      </details>
      <details>
        <summary>All {found.edits.length} edits</summary>
        <div className="trust-scroll">
          <table className="trust-table">
            <thead>
              <tr>
                <th>Edit</th>
                <th>What it does</th>
                <th>AI fully right</th>
                <th>Static analysis fully right</th>
              </tr>
            </thead>
            <tbody>
              {found.edits.map((e) => (
                <tr key={e.title}>
                  <th scope="row">{e.title}</th>
                  <td>{e.changes ? "Changes a result" : "Changes nothing"}</td>
                  <td>
                    {e.asked
                      ? `${e.model} of ${e.asked} times`
                      : "Not asked yet"}
                  </td>
                  <td>{e.rules ? "Yes" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

/** What the fixed rules say about deleted code, against what really stopped. */
function AboutDeletions({ found }: { found: S["Deletions"] }) {
  const sum = (of: (p: S["Deleted"]) => number) =>
    found.projects.reduce((n, p) => n + of(p), 0);
  const tested = found.projects.filter((p) => p.tested);
  const mistakes = (n: number) =>
    n ? `${n} files were named by mistake.` : "No file was named by mistake.";
  return (
    <section className="trust-block" id="trust-deletions">
      <h2>Is it right about what a deletion breaks?</h2>
      <p className="trust-note">
        We deleted a function or class that other code uses, picked at random,{" "}
        {sum((p) => p.deletions)} times in copies of {found.projects.length}{" "}
        large real projects. Each time every Python file was really loaded,
        before and after. No AI has a part in this.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Project</th>
              <th>Named exactly the files that cannot load</th>
              <th>Files that cannot load, and were named</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">
                All {found.projects.length} together
                <small>
                  {sum((p) => p.files).toLocaleString()} files,{" "}
                  {sum((p) => p.deletions)} deletions.{" "}
                  {mistakes(sum((p) => p.false_alarms))}
                </small>
              </th>
              <Counted n={sum((p) => p.exact)} of={sum((p) => p.deletions)} />
              <Counted n={sum((p) => p.found)} of={sum((p) => p.not_loading)} />
            </tr>
            {found.projects.map((p) => (
              <tr key={p.project}>
                <th scope="row">
                  {p.project}
                  <small>
                    {p.files} files, {p.deletions} deletions.{" "}
                    {mistakes(p.false_alarms)}
                  </small>
                </th>
                <Counted n={p.exact} of={p.deletions} />
                <Counted n={p.found} of={p.not_loading} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {tested.length > 0 && (
        <>
          <h3>Does the first test it suggests really fail?</h3>
          <p className="trust-note">
            For this the project’s own tests were run after each deletion. That
            was done for {tested.map((p) => p.project).join(" and ")}, whose
            tests are here. The other {found.projects.length - tested.length}{" "}
            are installed as packages, and those do not contain tests, so this
            was not measured for them.
          </p>
          <div className="trust-scroll">
            <table className="trust-table">
              <thead>
                <tr>
                  <th>Project</th>
                  <th>The first test to run really fails</th>
                </tr>
              </thead>
              <tbody>
                {tested.length > 1 && (
                  <tr>
                    <th scope="row">
                      These {tested.length} together
                      <small>
                        {sum((p) => (p.tested ? p.deletions : 0))} deletions
                      </small>
                    </th>
                    <Counted
                      n={sum((p) => p.first_test)}
                      of={sum((p) => p.noticed)}
                    />
                  </tr>
                )}
                {tested.map((p) => (
                  <tr key={p.project}>
                    <th scope="row">
                      {p.project}
                      <small>{p.deletions} deletions</small>
                    </th>
                    <Counted
                      n={p.first_test}
                      of={p.noticed}
                      none="no test noticed"
                    />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="trust-note after">
        Measured on {found.measured_on}. For the tests, only deletions that some
        test notices are counted. Files that are missed are mostly loaded in a
        way that only shows while the program runs, or by compiled code. “Cannot
        load” is known for Python alone: other languages find such a mistake
        when the program is built.
      </p>
    </section>
  );
}

const SIDES = [
  ["mistake", "How easily a change goes wrong"],
  ["damage", "What is hit if it does"],
] as const;

/** How often "Fix with AI" wrote the code that was expected. */
function Corrections({ found }: { found: S["Repairs"] }) {
  return (
    <section className="trust-block" id="trust-repairs">
      <h2>How often is the corrected code right?</h2>
      <p className="trust-note">
        We left {found.drafts.length} drafts broken or half done, as it happens
        while somebody types, and wrote down what a good repair ends with. Then
        “Fix with AI” was asked {found.groups.reduce((n, g) => n + g.asked, 0)}{" "}
        times. Its code was compared with ours, not run.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Project</th>
              <th>First repair as expected</th>
              <th>One of its repairs as expected</th>
            </tr>
          </thead>
          <tbody>
            {found.groups.map((g) => (
              <tr key={g.project}>
                <th scope="row">
                  {PROJECTS[g.project]?.[0] ?? g.project}
                  <small>
                    {g.drafts} drafts.{" "}
                    {g.unseen
                      ? "Kept back until the feature was finished."
                      : "Used while the feature was built."}
                  </small>
                </th>
                <Counted n={g.first} of={g.asked} />
                <Counted n={g.any} of={g.asked} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>All {found.drafts.length} drafts</summary>
        <div className="trust-scroll">
          <table className="trust-table">
            <thead>
              <tr>
                <th>What went wrong</th>
                <th>First repair as expected</th>
              </tr>
            </thead>
            <tbody>
              {found.drafts.map((d, i) => (
                <tr key={i}>
                  <th scope="row">{d.title}</th>
                  <td>
                    {d.first} of {d.asked} times
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="trust-note after">
        Its limits: measured on {found.measured_on} with {found.model} (
        {found.answered_by}), on small Python files. CodeAtlas parses every
        repair and looks at each known use again before it offers it. That does
        not show whether the code does what you want, so read it first.
      </p>
    </section>
  );
}

const share = (n: number) => Math.round(n * 100) + "%";

/** Where the two halves of the risk come from, and how well they did. */
function RiskBasis({
  found,
  chances,
  study,
}: {
  found: S["Planted"];
  chances: S["Chance"][];
  study?: S["Study"] | null;
}) {
  const [own, ...others] = found.trials;
  if (!own) return null;
  const cobol = found.cobol;
  return (
    <section className="trust-block" id="trust-risk">
      <h2>What the risk is based on</h2>
      <p className="trust-note">
        Risk is <b>how likely</b> something goes wrong, times <b>how far</b> it
        goes. Nobody hands out points for either: both come from code that we
        ran.
      </p>
      <h3>How far does a mistake spread?</h3>
      <p className="trust-note">
        We planted {own.mistakes} small mistakes in copies of CodeAtlas, one at
        a time, such as a <code>&lt;</code> that became <code>&lt;=</code>. Then
        we ran the tests of CodeAtlas and looked where each mistake was noticed.{" "}
        {own.spread} of them broke tests in several places. The more files
        relied on the spot, the more often that happened. The risk score is this
        share.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Other files that rely on it</th>
              <th>Mistakes planted</th>
              <th>Spread to several places</th>
              <th>What the score says</th>
            </tr>
          </thead>
          <tbody>
            {own.groups.map((g) => (
              <tr key={g.users}>
                <th scope="row">{g.users}</th>
                <td>{g.mistakes}</td>
                <td className="score">
                  <b>{share(g.spread)}</b>
                  <i aria-hidden="true">
                    <span style={{ width: share(g.spread) }} />
                  </i>
                </td>
                <td>{share(g.said)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>Does it put the right code first?</h3>
      <p className="trust-note">
        If you pick one mistake that spread and one that did not, how often does
        the score rate the first one higher? 50% is a coin toss.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>Project</th>
              <th>Mistakes planted</th>
              <th>Our old points</th>
              <th>The score now</th>
            </tr>
          </thead>
          <tbody>
            {[own, ...others].map((t) => (
              <tr key={t.project}>
                <th scope="row">
                  {t.project}
                  <small>
                    {t.unseen
                      ? "Nothing was learned from it"
                      : "Learned here. Each file was scored without its own mistakes"}
                  </small>
                </th>
                <td>{t.mistakes}</td>
                <td>{t.before == null ? "Not tried" : share(t.before)}</td>
                <td className="score">
                  <b>{share(t.now)}</b>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cobol && (
        <>
          <h3>And in COBOL?</h3>
          <p className="trust-note">
            COBOL programs seldom call each other. One writes a file and the
            next one reads it, so a mistake travels with the data. That is why
            COBOL has a trial and numbers of its own. We took CardDemo, a credit
            card system published by AWS, and ran {cobol.jobs} of its batch jobs
            in order, like one day at a bank. Then we planted{" "}
            {cobol.trial.mistakes} small mistakes, one at a time, and ran them
            again. After {cobol.trial.spread} of them two or more jobs came out
            different.
          </p>
          <div className="trust-scroll">
            <table className="trust-table">
              <thead>
                <tr>
                  <th>Jobs and programs that run it or read its data</th>
                  <th>Mistakes planted</th>
                  <th>Changed several jobs</th>
                  <th>What the score says</th>
                </tr>
              </thead>
              <tbody>
                {cobol.trial.groups.map((g) => (
                  <tr key={g.users}>
                    <th scope="row">{g.users}</th>
                    <td>{g.mistakes}</td>
                    <td className="score">
                      <b>{share(g.spread)}</b>
                      <i aria-hidden="true">
                        <span style={{ width: share(g.spread) }} />
                      </i>
                      {!g.spread && (
                        <small>
                          Good: none of the {g.mistakes} went further, as
                          nothing else uses that code
                        </small>
                      )}
                    </td>
                    <td>{share(g.said)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="trust-note">
            Asked to put the right one of two mistakes first, it does so in{" "}
            <b>{share(cobol.trial.now)}</b> of all pairs. With the numbers from
            Python, and without the files that programs share, it was{" "}
            {share(cobol.trial.before ?? 0)}. Each file was scored without its
            own mistakes. It is one system, and we had no second one to try it
            on.
          </p>
        </>
      )}
      <h3>How likely does an edit change a result?</h3>
      <p className="trust-note">
        For an edit in AI Impact this is multiplied with the share above. We ran
        edits before and after, and counted how often a result really differed.
      </p>
      <div className="trust-scroll">
        <table className="trust-table">
          <thead>
            <tr>
              <th>What was known</th>
              <th>A result changed</th>
              <th>Used in the score</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">
                Other code no longer fits, looked up in the code
              </th>
              <td>Certain</td>
              <td className="score">
                <b>100%</b>
              </td>
            </tr>
            {chances.map((c) => (
              <tr key={c.after}>
                <th scope="row">{c.after}</th>
                <td>
                  {c.changed} of {c.edits}
                </td>
                <td className="score">
                  <b>{c.percent}%</b>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>What it cannot tell</h3>
      <p className="trust-note">
        High starts at 50%, when more mistakes spread than not, and Medium at
        33%, when one in three does. Code that writes stored data or decides who
        may come in goes one level up, because that harm stays after the repair.
        This rule is ours and was not measured. The trials were done with Python
        and COBOL, so for other languages the share from Python is carried over.
        Use the score to decide what to look at first.
        {study &&
          ` Long functions were repaired more often later, in ${study.projects.length} open-source projects. That says where mistakes happen and not how far they go, so it is shown as a note and is not in the score.`}
      </p>
    </section>
  );
}

export default function Trust({ repo }: { repo: string }) {
  const [trust, results] = useState<S["Trust"]>(),
    [stats, show] = useState<S["Stats"]>(),
    [msg, message] = useState("Measuring…");
  useEffect(() => {
    let live = true;
    show(undefined);
    message(repo ? "Measuring…" : "Add a repository to measure it.");
    if (!repo) return;
    Promise.all([
      api.GET("/eval/trust"),
      api.GET("/repos/{repo}/stats", { params: { path: { repo } } }),
    ])
      .then(([a, b]) => {
        if (!live) return;
        if (!a.data || !b.data) throw Error("Report unavailable");
        results(a.data);
        show(b.data);
        message("");
      })
      .catch((e) => live && message(String(e)));
    return () => {
      live = false;
    };
  }, [repo]);
  const total = stats
    ? groups.reduce((sum, [key]) => sum + (stats.links[key] ?? 0), 0)
    : 0;
  return (
    <div className="analysis trust">
      {msg && <p>{msg}</p>}
      {trust?.deletions && <AboutDeletions found={trust.deletions} />}
      {trust?.edits && <AboutEdits found={trust.edits} />}
      {trust?.repairs && <Corrections found={trust.repairs} />}
      {trust?.planted && (
        <RiskBasis
          found={trust.planted}
          chances={trust.chances ?? []}
          study={trust.risk}
        />
      )}
      {stats && (
        <section className="trust-block">
          <h2>Where every link leads</h2>
          <p className="trust-note">
            {stats.files.toLocaleString()} files ·{" "}
            {stats.nodes.toLocaleString()} symbols · {total.toLocaleString()}{" "}
            links between them, not counting what contains what
          </p>
          <div className="trust-bar" aria-hidden="true">
            {groups.map(([key]) => (
              <span
                key={key}
                className={key}
                style={{ flexGrow: stats.links[key] ?? 0 }}
              />
            ))}
          </div>
          <ul className="trust-legend">
            {groups.map(([key, label, meaning]) => (
              <li key={key} className={key}>
                <b>{percent((stats.links[key] ?? 0) / Math.max(1, total))}</b>
                <strong>{label}</strong>
                <span>
                  {(stats.links[key] ?? 0).toLocaleString()} links. {meaning}
                </span>
              </li>
            ))}
          </ul>
          {stats.errors.length > 0 && (
            <details>
              <summary>
                {stats.errors.length} files could not be read in full
              </summary>
              <pre>{stats.errors.join("\n")}</pre>
            </details>
          )}
        </section>
      )}
      {trust && trust.measured.length > 0 && <Measured trust={trust} />}
      {trust?.choosing && <Choosing found={trust.choosing} />}
      {trust && Object.keys(trust.checks).length > 0 && (
        <section className="trust-block">
          <h2>Our own small checks</h2>
          <p className="trust-note">
            Tiny projects we wrote and labelled ourselves, to notice when a
            change breaks something that worked. Passing them is expected. It
            does not say how accurate the map of your code is.
          </p>
          <ul className="trust-checks">
            {Object.entries(trust.checks).map(([lang, r]) => {
              const good = r.precision === 1 && r.recall === 1;
              return (
                <li key={lang} className={good ? "good" : "bad"}>
                  <b>{languages[lang] ?? lang}</b>
                  <span>
                    {good
                      ? `all ${r.labelled} links as expected`
                      : `${percent(r.recall)} of ${r.labelled} links found, ${percent(r.precision)} of those drawn right`}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
