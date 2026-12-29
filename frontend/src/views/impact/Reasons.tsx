import type { components } from "../../api/schema";

type S = components["schemas"];

/** Whether an answer was compared with what really happened. */
export const Basis = ({ measured }: { measured?: boolean }) => (
  <i
    className={"based " + (measured ? "measured" : "judged")}
    title={
      measured
        ? "Learned from code that was run"
        : "Read from the code. Nothing was measured for it"
    }
  >
    {measured ? "Measured" : "Read from the code"}
  </i>
);

/** The two or three questions that the risk answers. Nothing in it adds points. */
export function Answers({ answers }: { answers: S["RiskAnswer"][] }) {
  return (
    <ul className="risk-answers">
      {answers.map((a) => (
        <li key={a.key} data-key={a.key} data-says={a.says}>
          <span>{a.asks}</span>
          <b>{a.says}</b>
          <p>{a.why}.</p>
          <Basis measured={a.measured} />
        </li>
      ))}
    </ul>
  );
}

/** What was counted or read in the code beside those answers. */
export default function Reasons({ reasons }: { reasons: S["Reason"][] }) {
  const groups = [
    ["What is known to break", reasons.filter((r) => r.about === "chance")],
    [
      "Good to know",
      reasons.filter((r) => r.about !== "chance" && r.about !== "harm"),
    ],
  ] as const;
  return groups.map(
    ([title, group]) =>
      group.length > 0 && (
        <section key={title} className="side">
          <h3>{title}</h3>
          <ul className="reasons">
            {group.map((r) => (
              <li key={r.text}>
                <span aria-hidden="true">·</span>
                <div>
                  {r.text}
                  {r.because && <small>{r.because}</small>}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ),
  );
}
