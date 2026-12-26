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

export default function Trust({ repo }: { repo: string }) {
  const [evals, results] = useState<Record<string, S["Evaluation"]>>({}),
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
      {Object.keys(evals).length > 0 && (
        <section className="trust-block">
          <h2>Checked against hand-labelled code</h2>
          <p className="trust-note">
            Precision: of the links drawn, how many are right. Recall: of the
            links that should be there, how many were found. The samples are
            small, so these do not show how much is missed in a large system.
          </p>
          <div className="trust-cards">
            {Object.entries(evals).map(([lang, r]) => (
              <article key={lang}>
                <h3>{languages[lang] ?? lang}</h3>
                <dl>
                  <div>
                    <dt>Precision</dt>
                    <dd>{percent(r.precision)}</dd>
                  </div>
                  <div>
                    <dt>Recall</dt>
                    <dd>{percent(r.recall)}</dd>
                  </div>
                </dl>
                <small>{r.labelled} labelled links</small>
                <details>
                  <summary>By kind of link</summary>
                  <table>
                    <thead>
                      <tr>
                        <th>Kind</th>
                        <th>Precision</th>
                        <th>Recall</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(r.per_kind).map(([kind, v]) => (
                        <tr key={kind}>
                          <td>{kind.toLowerCase().replaceAll("_", " ")}</td>
                          <td>{percent(v.precision)}</td>
                          <td>{percent(v.recall)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
