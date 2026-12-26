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
const percent = (v: number) => Math.round(v * 100) + "%";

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
