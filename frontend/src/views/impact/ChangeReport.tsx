import React from "react";
import { Icon } from "../../components/Icons";
import type { components } from "../../api/schema";
import { fileName } from "../../lib/names";
import Reasons, { Answers } from "./Reasons";

type Report = components["schemas"]["Report"];
type Step = components["schemas"]["Step"];
type Trail = components["schemas"]["Trail"];
type Rule = components["schemas"]["Rule"];
type Check = components["schemas"]["Check"];

const GUARDS: Record<string, string> = {
  breaking: "Breaking",
  changed: "Changed",
  added: "Added",
  access: "Access",
  checks: "Check",
  handling: "Errors",
};
const STORES = ["table", "datafile", "common_block"];
const TONES: Record<string, string> = {
  High: "var(--danger)",
  Medium: "var(--warning)",
  Low: "var(--success)",
};
const EFFECTS: [string, string][] = [
  ["changed", "In the code you are changing"],
  ["depends", "Decided after your code runs"],
  ["calls", "Enforced by code yours calls"],
];
const KINDS: Record<string, string> = {
  endpoint: "API",
  cics_txn: "Transaction",
  jcl_job: "Job",
};
const plural = (n: number, one: string, many = one + "s") =>
  `${n} ${n === 1 ? one : many}`;

/** Ticked checks stay ticked when the same change is checked again. */
function useTicks(key: string) {
  const read = () => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? "[]") as string[];
    } catch {
      return [];
    }
  };
  const [ticks, setTicks] = React.useState<string[]>(read);
  React.useEffect(() => setTicks(read()), [key]);
  function toggle(check: string) {
    const next = ticks.includes(check)
      ? ticks.filter((t) => t !== check)
      : [...ticks, check];
    setTicks(next);
    try {
      if (next.length) localStorage.setItem(key, JSON.stringify(next));
      else localStorage.removeItem(key);
    } catch {
      /* Storage can be disabled. */
    }
  }
  return [ticks, toggle] as const;
}

function StepChip({
  step,
  open,
  first = false,
}: {
  step: Step;
  open: (id: string) => void;
  first?: boolean;
}) {
  const store = STORES.includes(step.kind);
  const tag = step.changed
    ? "Your change"
    : store
      ? "Data"
      : (KINDS[step.kind] ?? (first && "Start"));
  const look = step.changed
    ? " changed"
    : store
      ? " store"
      : tag
        ? " entry"
        : "";
  return (
    <button
      className={"step" + look}
      title={step.path ? `${step.path}:${step.line}` : step.name}
      onClick={() => open(step.id)}
    >
      {tag && <small>{tag}</small>}
      {step.name}
    </button>
  );
}

function TrailRow({
  trail,
  open,
}: {
  trail: Trail;
  open: (id: string) => void;
}) {
  const [whole, setWhole] = React.useState(false);
  const { steps, data, branch } = trail;
  const hidden = whole || steps.length <= 5 ? 0 : steps.length - 4;
  // The start, the change and what leads up to it say the most.
  const shown = hidden ? [steps[0], ...steps.slice(hidden + 1)] : steps;
  const arrow = (verb: string) => (
    <span className="arrow" aria-label={verb || "then"}>
      {["writes", "reads"].includes(verb) && <small>{verb}</small>}→
    </span>
  );
  return (
    <li>
      <div className="trail">
        {shown.map((step, i) => (
          <React.Fragment key={step.id}>
            {i > 0 && arrow(step.verb ?? "")}
            {i === 1 && hidden > 0 && (
              <>
                <button className="more" onClick={() => setWhole(true)}>
                  {hidden} more
                </button>
                {arrow("")}
              </>
            )}
            <StepChip step={step} open={open} first={!i && trail.entry} />
          </React.Fragment>
        ))}
        {!branch &&
          data?.map((step) => (
            <React.Fragment key={step.id}>
              {arrow(step.verb ?? "")}
              <StepChip step={step} open={open} />
            </React.Fragment>
          ))}
      </div>
      {branch && (
        <div className="trail then">
          <span>
            and <b>{branch}</b> goes on to
          </span>
          {data?.map((step) => (
            <React.Fragment key={step.id}>
              {arrow(step.verb ?? "")}
              <StepChip step={step} open={open} />
            </React.Fragment>
          ))}
        </div>
      )}
      {!trail.sure && (
        <p className="report-hint">
          Part of this path is inferred, so check it in the code.
        </p>
      )}
    </li>
  );
}

function RuleRow({ rule, open }: { rule: Rule; open: (id: string) => void }) {
  return (
    <li>
      <div>
        <b>{rule.kind === "refusal" ? `“${rule.text}”` : rule.text}</b>
        {rule.when && (
          <>
            {" "}
            when <code>{rule.when}</code>
          </>
        )}
      </div>
      <button className="where" onClick={() => open(rule.node)}>
        {rule.name} · {fileName(rule.path)}:{rule.line}
      </button>
    </li>
  );
}

function CheckRow({
  check,
  done,
  toggle,
  open,
}: {
  check: Check;
  done: boolean;
  toggle: () => void;
  open: (id: string) => void;
}) {
  return (
    <li className={done ? "done" : ""}>
      <label>
        <input type="checkbox" checked={done} onChange={toggle} />
        <span>
          <b>{check.title}</b>
          {check.doubt && <small className="doubt">{check.doubt}</small>}
          {check.hint && <small>{check.hint}</small>}
          {!!check.tests?.length && (
            <small className={check.doubt ? "" : "covered"}>
              Reached by {check.tests.slice(0, 2).join(" and ")}
            </small>
          )}
        </span>
      </label>
      <button className="where" onClick={() => open(check.node)}>
        See code
      </button>
    </li>
  );
}

/** The answer to "what happens if I change this", most important first. */
export default function ChangeReport({
  repo,
  report,
  example,
  open,
  openCode,
  ask,
  askLabel,
  study,
}: {
  repo: string;
  report: Report;
  /** Shown before the user picked anything. */
  example: boolean;
  open: (id: string) => void;
  openCode: (id: string) => void;
  /** Asks in words what this change could do. */
  ask?: () => void;
  askLabel?: string;
  /** Opens the study that the score was compared with. */
  study?: () => void;
}) {
  const { impact, checks, rules, trails } = report;
  const [ticks, toggle] = useTicks(
    `codeatlas-checks:${repo}:${impact.changed.join()}`,
  );
  const [copied, setCopied] = React.useState("");
  const top = React.useRef<HTMLElement>(null);
  const missing = checks.filter((c) => c.missing);
  const doubted = checks.filter((c) => !c.missing && c.doubt);
  const covered = checks.filter((c) => !c.missing && !c.doubt);
  // Two checks can read the same, so each goes by its place in the code as well.
  const names = new Map<Check, string>();
  const used = new Map<string, number>();
  for (const c of checks) {
    const name = c.node + " " + c.title;
    const again = used.get(name) ?? 0;
    used.set(name, again + 1);
    names.set(c, name + (again ? " " + again : ""));
  }
  const ticked = (c: Check) => ticks.includes(names.get(c)!);
  const done = missing.filter(ticked).length;
  const entries = trails.filter((t) => t.entry).length;
  // The copied checklist has the same checks in the same order.
  const text = () => {
    let at = 0;
    return (report.markdown ?? "").replace(/^- \[ \]/gm, (box) => {
      const check = checks[at++];
      return check && ticked(check) ? "- [x]" : box;
    });
  };
  async function copy() {
    try {
      await navigator.clipboard.writeText(text());
      setCopied("Copied");
    } catch {
      setCopied("Copying is blocked by the browser");
    }
    setTimeout(() => setCopied(""), 2200);
  }
  const row = (c: Check) => (
    <CheckRow
      key={names.get(c)}
      check={c}
      done={ticked(c)}
      toggle={() => toggle(names.get(c)!)}
      open={openCode}
    />
  );
  const jump = (id: string) =>
    top.current
      ?.closest(".change-report")
      ?.querySelector("#" + id)
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  const tiles: [string, number, string, string][] = [
    [
      "report-breaks",
      entries ? report.trail_count : 0,
      entries && report.trail_count === 1
        ? "API or job affected"
        : "APIs and jobs affected",
      "lead to this code",
    ],
    [
      "report-rules",
      report.rule_count,
      report.rule_count === 1 ? "business rule" : "business rules",
      "in or around this code",
    ],
    [
      "report-tests",
      report.missing,
      report.missing === 1 ? "test is missing" : "tests are missing",
      report.unsure
        ? `and ${plural(report.unsure, "weak one")}`
        : report.missing
          ? "see the checklist"
          : checks.length
            ? "every check has one"
            : "no check applies here",
    ],
    [
      "report-run",
      report.test_count,
      report.test_count === 1 ? "test to run" : "tests to run",
      "most likely to fail first",
    ],
  ];
  const design = report.design;
  const promises = [
    [
      "Changes to the API",
      "What programs that call this API will notice.",
      design?.api,
    ],
    [
      "Changes to stored data",
      "What the migrations in this change do to the data that is already there.",
      design?.data,
    ],
    [
      "Checks and permissions",
      "Who may do something, what is refused and how errors are handled. Read from the code, not tried out.",
      design?.guards,
    ],
  ] as const;
  const again = (t: Step) => (
    <li key={t.id}>
      <StepChip step={t} open={open} />
      <small>
        {t.verb === "runs the change"
          ? "Runs the changed code"
          : "Names the same things, though no call to it was found"}
        {t.path && ` · ${t.path}`}
      </small>
    </li>
  );
  const cobol =
    impact.changed.length > 0 &&
    impact.changed.every((id) => id.split(":")[1] === "cbl");
  return (
    <div className="change-report">
      {example && (
        <p className="report-hint">
          This is an example: the code most relied on in this project. Pick your
          own change above.
        </p>
      )}
      <section
        ref={top}
        className="verdict"
        aria-label="Verdict"
        style={
          {
            "--tone": TONES[impact.level],
            "--risk": impact.risk * 3.6 + "deg",
          } as React.CSSProperties
        }
      >
        <div className="verdict-head">
          <i title="Of 100 mistakes in code like this, so many would spread">
            <b>{impact.risk}%</b>
          </i>
          <div>
            <h2>{impact.level} risk</h2>
            <p>
              {impact.changed.length ? "Changing " : ""}
              <b>{report.subject}</b>
              {impact.says && " · " + impact.says}
            </p>
          </div>
          <button onClick={copy}>
            <Icon name={copied === "Copied" ? "check" : "link"} size={15} />
            {copied || "Copy report"}
          </button>
        </div>
        <p className="advice">{report.advice}</p>
        {ask && impact.changed.length > 0 && (
          <button className="ask-about" onClick={ask}>
            <Icon name="spark" size={15} />
            {askLabel}
          </button>
        )}
        <Answers answers={impact.answers ?? []} />
        <Reasons reasons={impact.reasons} />
        <div className="basis" data-level={report.basis.level}>
          <b>{report.basis.level} evidence</b>
          <p>{report.basis.text}</p>
          {report.basis.limits && (
            <details>
              <summary>How far to trust this</summary>
              <p>{report.basis.limits}</p>
            </details>
          )}
        </div>
        {(impact.answers?.length ?? 0) > 0 && (
          <details className="based-on">
            <summary>How is this worked out?</summary>
            <p>
              Risk is how likely something goes wrong, times how far it goes.
              Nobody hands out points.
            </p>
            {cobol ? (
              <p>
                <b>How far:</b> we planted small mistakes in the COBOL programs
                of a credit card system and ran its batch jobs in order, to see
                which jobs come out different. The more jobs and programs run
                the code or read its data, the more of its mistakes spread. The
                percentage comes from that trial.
              </p>
            ) : (
              <p>
                <b>How far:</b> we planted small mistakes in copies of CodeAtlas
                and ran its tests, to see what else each of them breaks. The
                more code relies on some code, the more of its mistakes spread.
                The percentage comes from that trial.
              </p>
            )}
            <p>
              <b>Whether the harm stays:</b> wrong stored data and an open door
              are not put right by repairing the code. So they raise the level
              by one. That rule is ours.
            </p>
            <p>
              A mistake that spreads is not always noticed by customers, and the
              trials were done with Python and COBOL. So use it to decide what
              to look at first.
            </p>
            {study && (
              <button className="where" onClick={study}>
                See the trial and how well it does
              </button>
            )}
          </details>
        )}
        {report.notes.map((n) => (
          <p className="report-hint" key={n}>
            {n}.
          </p>
        ))}
        {report.changed.length > 1 && (
          <details>
            <summary>
              {plural(report.changed.length, "piece")} of code in this change
            </summary>
            <div className="trail">
              {report.changed.map((s) => (
                <StepChip
                  key={s.id}
                  step={{ ...s, changed: false }}
                  open={open}
                />
              ))}
            </div>
          </details>
        )}
      </section>

      <nav className="report-tiles" aria-label="Parts of this report">
        {tiles.map(([id, n, label, hint]) => (
          <button
            key={id}
            className={id === "report-tests" && n ? "warn" : ""}
            onClick={() => jump(id)}
          >
            <b>{n}</b>
            <span>{label}</span>
            <small>{hint}</small>
          </button>
        ))}
      </nav>

      {promises.map(
        ([title, note, found]) =>
          !!found?.length && (
            <section key={title}>
              <h2>{title}</h2>
              <p>{note}</p>
              <ul className="promises">
                {found.slice(0, 12).map((p) => (
                  <li key={p.text} data-kind={p.kind}>
                    <em>{GUARDS[p.kind]}</em>
                    <span>
                      {p.text}
                      {p.path && <small>{` ${p.path}:${p.line}`}</small>}
                    </span>
                  </li>
                ))}
              </ul>
              {found.length > 12 && (
                <p className="report-hint">and {found.length - 12} more</p>
              )}
            </section>
          ),
      )}

      {design &&
        design.violations!.length +
          design.cycles!.length +
          design.crossings!.length +
          (design.known ?? 0) >
          0 && (
          <section>
            <h2>Changes to the structure</h2>
            {!!design.known && (
              <p className="report-hint">
                {plural(design.known, "link")} that break a layer rule were
                there before this change, and do not count against it.
              </p>
            )}
            {(
              [
                ["Breaks a layer rule of this project", design.violations!],
                ["New circular dependency", design.cycles!],
                ["New links between parts of the code", design.crossings!],
              ] as const
            ).map(
              ([title, found]) =>
                found.length > 0 && (
                  <React.Fragment key={title}>
                    <h3>{title}</h3>
                    <ul className="plain">
                      {found.slice(0, 8).map((row) => (
                        <li key={row}>{row}</li>
                      ))}
                      {found.length > 8 && <li>and {found.length - 8} more</li>}
                    </ul>
                  </React.Fragment>
                ),
            )}
          </section>
        )}

      <section id="report-breaks">
        <h2>What breaks</h2>
        <p>
          {!impact.changed.length && !trails.length
            ? "The edit is in no function or class, and nothing was found that uses it."
            : entries
              ? "How each API or job reaches your change, and the data behind it."
              : "No API or job leads here. This is the code around your change."}
        </p>
        <ol className="trails">
          {trails.map((t) => (
            <TrailRow key={t.steps[0].id} trail={t} open={open} />
          ))}
        </ol>
        {report.trail_count > trails.length && (
          <p className="report-hint">
            Showing {trails.length} of {report.trail_count}. The map shows the
            rest.
          </p>
        )}
      </section>

      <section id="report-rules">
        <h2>Business rules affected</h2>
        {!rules.length && (
          <p>No rule was found in this code or in the code around it.</p>
        )}
        {EFFECTS.map(([effect, title]) => {
          const group = rules.filter((r) => r.effect === effect);
          return (
            group.length > 0 && (
              <React.Fragment key={effect}>
                <h3>{title}</h3>
                <ul className="rules">
                  {group.map((r) => (
                    <RuleRow
                      key={r.node + r.line + r.text}
                      rule={r}
                      open={openCode}
                    />
                  ))}
                </ul>
              </React.Fragment>
            )
          );
        })}
        {report.rule_count > rules.length && (
          <p className="report-hint">
            Showing {rules.length} of {report.rule_count}.
          </p>
        )}
      </section>

      <section id="report-tests">
        <h2>Missing tests</h2>
        <p>
          {missing.length
            ? `No test was found for these. Tick them off as you write them: ${done} of ${missing.length} done.`
            : checks.length
              ? "Every check below is already reached by a test."
              : "No check applies to this change, so none can be missing."}
        </p>
        <ul className="checks">{missing.map(row)}</ul>
        {doubted.length > 0 && (
          <>
            <h3>Run by a test, but not checked</h3>
            <p className="report-hint">
              Judged from the words in the tests, so read them before you rely
              on this.
            </p>
            <ul className="checks">{doubted.map(row)}</ul>
          </>
        )}
        {report.check_count > checks.length && (
          <p className="report-hint">
            Showing {checks.length} of {report.check_count} checks.
          </p>
        )}
        {covered.length > 0 && (
          <details open={!missing.length && !doubted.length}>
            <summary>
              {plural(covered.length, "check")} a test already reaches
            </summary>
            <p className="report-hint">
              A test runs this code and looks at a result. Make sure it is this
              one.
            </p>
            <ul className="checks">{covered.map(row)}</ul>
          </details>
        )}
      </section>

      <section id="report-run">
        <h2>Tests to run again</h2>
        {report.tests.length ? (
          <>
            <p>
              Start with the first ones: they are the most likely to fail if
              this change breaks something.
            </p>
            <ol className="run-first">{report.tests.slice(0, 5).map(again)}</ol>
            {report.tests.length > 5 && (
              <details>
                <summary>
                  Then {plural(report.test_count - 5, "more test")}
                </summary>
                <ol className="run-first" start={6}>
                  {report.tests.slice(5).map(again)}
                </ol>
                {report.test_count > report.tests.length && (
                  <p className="report-hint">
                    and {report.test_count - report.tests.length} more
                  </p>
                )}
              </details>
            )}
          </>
        ) : (
          <p>No existing test reaches this code.</p>
        )}
      </section>

      {!!report.stops?.length && (
        <section id="report-stops">
          <h2>Where this analysis stops</h2>
          <p>
            These calls lead somewhere the source of this project does not show.
            Anything that breaks past them is not in this report.
          </p>
          <ul className="run-first">
            {report.stops.map((s) => (
              <li key={s.id + s.name}>
                <button
                  className="step"
                  title={`${s.path}:${s.line}`}
                  onClick={() => open(s.id)}
                >
                  {s.by} → {s.name}
                </button>
                <small>
                  {s.known
                    ? "Part of a library, which is not read"
                    : "Nothing in the source says what this is"}
                  {` · ${s.path}:${s.line}`}
                </small>
              </li>
            ))}
          </ul>
          {(report.stop_count ?? 0) > report.stops.length && (
            <p className="report-hint">
              and {(report.stop_count ?? 0) - report.stops.length} more
            </p>
          )}
        </section>
      )}
    </div>
  );
}
