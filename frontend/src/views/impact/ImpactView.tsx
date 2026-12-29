import React from "react";
import { api, type Atlas } from "../../lib/client";
import type { components } from "../../api/schema";
import { useModel } from "../../lib/assistant";
import ChangePicker, { hotspots, type Change } from "./ChangePicker";
import ChangeReport from "./ChangeReport";
import ImpactMap from "./ImpactMap";
import type { Story } from "../../city/CityStage";
import "./impact-view.css";

type Report = components["schemas"]["Report"];

/** One page that says what a change breaks, and how risky it is. */
export default function ImpactView({
  repo,
  name,
  revision,
  graph,
  id,
  autoImpact,
  consumeImpact,
  pick,
  openCode,
  highlight,
  tell,
  onEdit,
  onAsk,
  onStudy,
}: {
  /** Asks a question about some code. */
  onAsk: (id: string, question: string) => void;
  /** Opens what the risk score is based on. */
  onStudy: () => void;
  /** Opens AI Impact with the file of some code. */
  onEdit: (id: string) => void;
  repo: string;
  name: string;
  revision: number;
  graph: Atlas;
  id: string;
  autoImpact: boolean;
  consumeImpact: () => void;
  pick: (id: string) => void;
  openCode: (id: string) => void;
  highlight: (ids: string[], changed?: string[]) => void;
  /** Lets the city act the report out. */
  tell: (story: Story) => void;
}) {
  const lookup = React.useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const checkable = (key: string) => {
    const n = lookup.get(key);
    return n && !["domain", "package"].includes(n.kind) ? n : undefined;
  };
  // Start with the selection; with none, show what a report looks like.
  const [change, setChange] = React.useState<Change | undefined>(() => {
    const first = checkable(id)?.id ?? hotspots(graph)[0]?.id;
    return first ? { kind: "code", id: first } : undefined;
  });
  const [example, setExample] = React.useState(!checkable(id));
  const [tab, setTab] = React.useState<Change["kind"]>("code");
  const [report, setReport] = React.useState<Report>();
  const [busy, setBusy] = React.useState(false);
  const [problem, setProblem] = React.useState("");
  const page = React.useRef<HTMLDivElement>(null);

  function check(next: Change) {
    setExample(false);
    setTab(next.kind);
    setChange(next);
    page.current?.scrollTo({ top: 0 });
  }
  // "Check a change" elsewhere in the app arrives here with a selection.
  React.useEffect(() => {
    if (!autoImpact) return;
    consumeImpact();
    if (checkable(id)) check({ kind: "code", id });
    else setMissing("Choose a file, class or function to get its report.");
  }, [autoImpact]);

  React.useEffect(() => {
    if (!change) return;
    if (change.kind === "code" && !lookup.has(change.id))
      return setProblem("That code is no longer in the project.");
    let live = true;
    setBusy(true);
    setProblem("");
    api
      .POST("/report", {
        body: {
          repo,
          ids: change.kind === "code" ? [change.id] : [],
          diff: change.kind === "diff" ? change.diff : "",
          base: change.kind === "git" ? change.base : null,
          head: change.kind === "git" ? change.head : null,
        },
      })
      .then(({ data, error }) => {
        if (!live) return;
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        if (!data)
          throw Error(
            typeof detail === "string"
              ? detail
              : "This change could not be checked.",
          );
        setReport(data);
        highlight(
          [...data.impact.changed, ...data.impact.affected.map((a) => a.id)],
          data.impact.changed,
        );
        tell({
          kind: "impact",
          changed: data.impact.changed,
          affected: data.impact.affected.map((a) => a.id),
          tests: data.tests.map((t) => t.id),
          trails: data.trails.map((t) => t.steps.map((s) => s.id)),
        });
      })
      .catch((e) => {
        if (!live) return;
        setReport(undefined);
        setProblem(e.message);
      })
      .finally(() => live && setBusy(false));
    return () => {
      live = false;
    };
  }, [repo, change, revision]);

  const model = useModel();
  const selected = checkable(id);
  const target = change?.kind === "code" ? change.id : "";
  const [missing, setMissing] = React.useState("");
  // A report on another Git version can name code this one does not have.
  const open = (key: string) => {
    const known = lookup.has(key);
    setMissing(known ? "" : "That code is not in the version now indexed.");
    if (known) pick(key);
    return known;
  };
  return (
    <div className="impact" ref={page}>
      <ChangePicker
        repo={repo}
        graph={graph}
        tab={tab}
        setTab={setTab}
        target={target}
        selected={selected?.id === target ? undefined : selected}
        busy={busy}
        onCheck={check}
        onEdit={onEdit}
      />
      {problem && (
        <p className="change-problem" role="alert">
          {problem}
        </p>
      )}
      {missing && (
        <p className="change-problem" role="status">
          {missing}
        </p>
      )}
      <p className="change-busy" role="status">
        {busy
          ? change?.kind === "git"
            ? "Reading both versions and working out what changes…"
            : "Working out what this change reaches…"
          : ""}
      </p>
      {!change && (
        <p className="arch-empty">No functions to check in this project.</p>
      )}
      {report && (
        <div className={busy ? "report-stale" : ""}>
          <ChangeReport
            repo={repo}
            report={report}
            example={example}
            open={open}
            openCode={(key) => open(key) && openCode(key)}
            askLabel={
              model ? "Ask AI what could go wrong" : "Ask what could go wrong"
            }
            // A question is about one piece of code, so not for a diff.
            ask={
              target && lookup.has(target)
                ? () => {
                    pick(target);
                    onAsk(
                      target,
                      `What could go wrong if I change ${lookup.get(target)!.name}, and what should I test first?`,
                    );
                  }
                : undefined
            }
            study={onStudy}
          />
          <ImpactMap
            result={report.impact}
            name={name}
            subject={report.subject}
            graph={graph}
            lookup={lookup}
            pick={pick}
            analyse={(key) => check({ kind: "code", id: key })}
          />
        </div>
      )}
    </div>
  );
}
