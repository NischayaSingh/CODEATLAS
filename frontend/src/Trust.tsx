import React, { useEffect, useState } from "react";
import { api } from "./client";
import type { components } from "./api/schema";
type S = components["schemas"];
const languages: Record<string, string> = {
  py_golden: "Python",
  cobol_golden: "COBOL",
  java_golden: "Java",
  fortran_golden: "FORTRAN",
};

export default function Trust({ repo }: { repo: string }) {
  const [evals, results] = useState<Record<string, S["Evaluation"]>>({}),
    [stats, show] = useState<S["Stats"]>(),
    [msg, message] = useState("Measuring fixtures…");
  useEffect(() => {
    let live = true;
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
  return (
    <div className="analysis">
      <h2>Trust report</h2>
      {msg}
      {stats && (
        <>
          <p>
            {stats.files} files · {stats.nodes} symbols · {stats.edges}{" "}
            relationships · {stats.timings.total?.toFixed(3)} s to index
          </p>
          <p>
            {(stats.unresolved_ratio * 100).toFixed(1)}% unresolved
            relationships. Exact and import-resolved edges carry confidence 1.0.
            Unresolved references carry confidence 0.4.
          </p>
          {stats.errors.length > 0 && (
            <details>
              <summary>Parse errors ({stats.errors.length})</summary>
              {stats.errors.join("\n")}
            </details>
          )}
        </>
      )}
      {Object.entries(evals).map(([lang, r]) => (
        <article key={lang}>
          <h3>
            {languages[lang] ?? lang} · F1 {r.f1.toFixed(3)}
          </h3>
          <table>
            <thead>
              <tr>
                {["Relationship", "Precision", "Recall", "F1"].map((v) => (
                  <th key={v}>{v}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(r.per_kind).map(([k, v]) => (
                <tr key={k}>
                  <td>{k}</td>
                  <td>{v.precision.toFixed(3)}</td>
                  <td>{v.recall.toFixed(3)}</td>
                  <td>{v.f1.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </article>
      ))}
    </div>
  );
}
