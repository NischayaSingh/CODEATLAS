import React from "react";
import { Icon } from "../../components/Icons";
import { api, type Atlas } from "../../lib/client";
import { modelChanged, useModel } from "../../lib/assistant";
import type { components } from "../../api/schema";
import type { Story } from "../../city/CityStage";
import { draftsOf, type OpenFile } from "../../lib/drafts";
import { Newest } from "../../lib/newest";
import {
  about,
  atOnce,
  names,
  progress,
  scope,
  type Syntax,
} from "../../lib/syntax";
import { hotspots } from "./ChangePicker";
import { Broken, Earlier } from "./Broken";
import ChangeReport from "./ChangeReport";
import Detect, { type Heard, type Parts } from "./Detect";
import DiskBar from "./DiskBar";
import EditorPane, { type EditorHandle, type Reveal } from "./EditorPane";
import Findings, { type Analysis } from "./Findings";
import type { Repair } from "./Mend";
import Calls from "./Calls";
import ImpactMap from "./ImpactMap";
import LowerPanel from "./LowerPanel";
import { Jump } from "./Summary";
import { EXAMPLES } from "./demo";
import "./impact-view.css";
import "./workbench.css";

type Schemas = components["schemas"];
type Hop = Schemas["Hop"];
/** How long typing has to pause before the drafts are checked. */
const PAUSE = 700;
/** The syntax is looked at sooner, and also when nothing else is checked. */
const SYNTAX_PAUSE = 250;
/** Longer than this, and checking waits to be asked. */
const SLOW = 5000;
const page = crypto.randomUUID();

type Result = {
  data: Analysis;
  /** Which edits it is about. */
  tick: number;
  /** How long the answer took to arrive, in ms. */
  took: number;
  /** The mismatches that the answer before it already had. */
  before: Set<string>;
};
const duration = (ms: number) =>
  ms < 1000
    ? Math.max(1, Math.round(ms)) + " ms"
    : (ms / 1000).toFixed(1) + " s";

/** What the server says when an edit began from a version that is not the newest. */
type Newer = {
  message: string;
  newest: string;
  name: string;
  /** Files that both changed. */
  files: string[];
};

const reason = (error: unknown, otherwise: string) => {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : otherwise;
};
function download(text: string, name: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/x-diff" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** What is known about the rest of the project while an edited file has an error. */
function Stops({
  a,
  syntax,
  edited,
}: {
  a?: Analysis;
  syntax: Syntax;
  edited: number;
}) {
  const errors = syntax.errors!;
  const unread = names(errors.map((e) => e.path));
  if (!errors.every((e) => e.certain !== false))
    return (
      <p>
        <b>
          Affected files: {errors.length < edited ? "incomplete" : "unknown"}.
        </b>{" "}
        What {unread} affects is not known.
      </p>
    );
  if (!a?.stopped) return null;
  const held = atOnce(a.stopped);
  return (
    <p>
      {held.length ? (
        <>
          <b>
            {held.length} more {held.length === 1 ? "file" : "files"} cannot
            load until this is repaired:
          </b>{" "}
          {names(held.map((h) => h.path))}.
        </>
      ) : (
        <>
          <b>{unread} cannot run until this is repaired.</b> No other file loads
          it.
        </>
      )}{" "}
      “Fix with AI” writes the corrected code.
    </p>
  );
}

/** Edit several files, and see what that could do to the rest before saving. */
export default function Workbench({
  repo,
  name,
  graph,
  selected,
  request,
  highlight,
  tell,
  saved,
  openProject,
  start,
}: {
  /** A guided example that was asked for; `count` goes up each time. */
  start?: { name: string; count: number };
  repo: string;
  name: string;
  graph: Atlas;
  /** The file of what is selected elsewhere. */
  selected?: { path: string; line: number };
  /** A file that was asked for; `count` goes up each time. */
  request?: Reveal;
  highlight: (ids: string[]) => void;
  tell: (story: Story) => void;
  /** A new version was stored, so the list of projects has grown. */
  saved: () => Promise<void>;
  openProject: (id: string) => void;
}) {
  const drafts = draftsOf(repo);
  React.useSyncExternalStore(drafts.subscribe, drafts.version);
  const [current, setCurrent] = React.useState("");
  const [compare, setCompare] = React.useState(false);
  /** The original was opened to show one line of it, not by the reader. */
  const peeked = React.useRef(false);
  const [reveal, setReveal] = React.useState<Reveal>();
  const [problem, setProblem] = React.useState("");
  const editor = React.useRef<EditorHandle>(null);
  const bench = React.useRef<HTMLDivElement>(null);
  const file = drafts.files.get(current);
  const edited = drafts.edited();
  const files = React.useMemo(
    () =>
      [
        ...new Set(
          graph.nodes.filter((n) => n.kind === "file").map((n) => n.path!),
        ),
      ].sort(),
    [graph],
  );

  const examples = React.useMemo(
    () => EXAMPLES.filter((x) => x.files.every((p) => files.includes(p))),
    [files],
  );
  const landmark = React.useMemo(
    () => examples[0]?.files[0] ?? hotspots(graph)[0]?.path ?? files[0],
    [graph, files, examples],
  );

  const go = React.useCallback(
    async (path: string, line?: number, version = "draft") => {
      setProblem("");
      try {
        const f = await drafts.open(path);
        setCurrent(path);
        // A line that the draft no longer has is shown in the original beside it.
        const old = version === "original" && drafts.differs(f);
        if (old && !compare) peeked.current = true;
        if (old) setCompare(true);
        else if (peeked.current) {
          peeked.current = false;
          setCompare(false);
        }
        // The results stand below the editor, so it may be out of sight.
        bench.current?.scrollTo({ top: 0, behavior: "smooth" });
        if (line)
          setReveal((r) => ({ path, line, old, count: (r?.count ?? 0) + 1 }));
      } catch (e) {
        setProblem(e instanceof Error ? e.message : String(e));
      }
    },
    [drafts, compare],
  );
  /** Puts corrected code into the editor, as if it was typed, so that undo works. */
  const use = React.useCallback(
    async (r: Repair) => {
      setProblem("");
      try {
        // All of them are there before the first one is changed.
        const opened = await Promise.all(
          r.files.map((f) => drafts.open(f.path)),
        );
        r.files.forEach((f, i) => drafts.write(opened[i], f.text));
        const [first] = r.files;
        const row = first.rows.find((x) => x.kind === "in");
        await go(first.path, row?.line);
      } catch (e) {
        setProblem(e instanceof Error ? e.message : String(e));
        throw e;
      }
    },
    [drafts, go],
  );
  // What was asked for, then drafts of an earlier visit, then what is selected.
  const started = React.useRef(false);
  React.useEffect(() => {
    if (started.current) return;
    started.current = true;
    void (async () => {
      const known = new Set(files);
      const left = drafts.stored().filter((p) => known.has(p));
      for (const path of left)
        await drafts.open(path).catch((e) => setProblem(e.message));
      if (request) return go(request.path, request.line);
      const first =
        left[0] ?? [...drafts.files.keys()][0] ?? selected?.path ?? landmark;
      if (first) await go(first, left.length ? undefined : selected?.line);
    })();
  }, []);
  const answered = React.useRef(request?.count);
  React.useEffect(() => {
    if (!request || answered.current === request.count) return;
    answered.current = request.count;
    void go(request.path, request.line);
  }, [request]);

  // The analysis ----------------------------------------------------------
  const [result, setResult] = React.useState<Result>();
  const newest = React.useRef(new Newest<Result>());
  const [busy, setBusy] = React.useState(false);
  const [failed, setFailed] = React.useState("");
  const [auto, setAuto] = React.useState(true);
  const [slow, setSlow] = React.useState(0);
  const [past, setPast] = React.useState<number[]>([]);
  const [told, setTold] = React.useState<Schemas["Explanation"]>();
  const [asking, setAsking] = React.useState(false);
  const running = React.useRef<AbortController>();
  const tick = drafts.tick;
  const stale = !!result && result.tick !== tick;

  // What the parsers say. It goes before everything else, for the rules and the model
  // alike, so it is asked for each draft by itself. An answer about an earlier one is
  // never used: a syntax error can go with the next key that is pressed.
  const [parsed, setParsed] = React.useState<Syntax>();
  const learn = React.useCallback(
    (found: Syntax) =>
      setParsed((last) =>
        (last?.revision ?? -1) > (found.revision ?? 0) ? last : found,
      ),
    [],
  );
  React.useEffect(() => {
    if (!drafts.edited().length) return setParsed(undefined);
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api
        .POST("/drafts/check", {
          body: { ...drafts.body(""), watch: [] },
          signal: controller.signal,
        })
        .then(({ data }) => data && !controller.signal.aborted && learn(data))
        // The analysis and the model's answer bring the same, so nothing is lost.
        .catch(() => {});
    }, SYNTAX_PAUSE);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [tick, drafts, learn]);
  const syntax = edited.length ? about(parsed, tick) : undefined;
  const errors = syntax?.errors ?? [];
  const rechecking = !!edited.length && !syntax && !!parsed?.errors?.length;

  const analyze = React.useCallback(async () => {
    running.current?.abort();
    const asked = drafts.body(page);
    const about = drafts.tick;
    if (!asked.files.length) {
      drafts.seen.clear();
      newest.current.take(about, undefined);
      setResult(undefined);
      setFailed("");
      setBusy(false);
      setPast([]);
      setTold(undefined);
      highlight([]);
      return;
    }
    const controller = (running.current = new AbortController());
    setBusy(true);
    setFailed("");
    const begun = performance.now();
    try {
      const { data, error, response } = await api.POST("/drafts/analyze", {
        body: asked,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (!data)
        throw Error(
          reason(error, `The edits could not be checked (${response.status}).`),
        );
      const took = performance.now() - begun;
      if (took > SLOW) {
        setSlow(took);
        setAuto(false);
      }
      // An early question can be answered after a later one.
      const before = new Set(
        newest.current.value?.data.breaks.map((b) => b.id),
      );
      const answer = { data, tick: data.revision, took, before };
      if (!newest.current.take(data.revision, answer)) return;
      for (const { id, kind, caller, target } of [
        ...data.breaks,
        ...data.unsettled,
      ])
        drafts.seen.set(id, { kind, caller, target });
      setResult(answer);
      if (data.syntax) learn({ ...data.syntax, revision: data.revision });
      setTold(undefined);
      // A score that lacks a part of the edits cannot be compared with the others.
      if (scope(data).whole)
        setPast((p) =>
          p.at(-1) === data.risk.score ? p : [...p, data.risk.score].slice(-6),
        );
      const { impact } = data.report;
      const ids = impact.affected.map((x) => x.id);
      highlight([...impact.changed, ...ids]);
      tell({
        kind: "impact",
        changed: impact.changed,
        affected: ids,
        tests: data.report.tests.map((t) => t.id),
        trails: data.report.trails.map((t) => t.steps.map((s) => s.id)),
      });
    } catch (e) {
      if (controller.signal.aborted) return;
      setFailed(e instanceof Error ? e.message : String(e));
    } finally {
      if (running.current === controller) setBusy(false);
    }
  }, [drafts, learn]);
  React.useEffect(() => {
    // An answer about earlier text is of no use any more.
    running.current?.abort();
    setBusy(false);
    setFailed("");
    if (!auto && drafts.edited().length) return;
    const timer = setTimeout(analyze, PAUSE);
    return () => clearTimeout(timer);
  }, [tick, auto, analyze]);
  React.useEffect(
    () => () => {
      running.current?.abort();
      drafts.keepAll();
    },
    [drafts],
  );

  const model = useModel();
  async function explain() {
    setAsking(true);
    const about = drafts.tick;
    const { data, error, response } = await api
      .POST("/drafts/explain", {
        body: { ...drafts.body(""), consent: true, to: model },
      })
      .catch((e) => ({
        data: undefined,
        error: { detail: String(e) },
        response: undefined,
      }));
    setAsking(false);
    if (response?.status === 409) modelChanged();
    if (about !== drafts.tick) return;
    if (data) setTold(data);
    else setFailed(reason(error, "The explanation failed."));
  }

  // One file is looked at in the list, the graph and the editor at once.
  const [chosen, setChosen] = React.useState("");
  /** What the AI answered. How likely the edit changes something depends on it. */
  const [byModel, setByModel] = React.useState<Heard>({
    count: 0,
    revision: -1,
  });
  const read = result?.data;
  const heard = byModel.revision === read?.revision ? byModel.risk : undefined;
  const a = React.useMemo(() => {
    if (!read || !heard) return read;
    const { score: risk, level, says, answers } = heard;
    const impact = { ...read.report.impact, risk, level, says, answers };
    return { ...read, risk: heard, report: { ...read.report, impact } };
  }, [read, heard]);
  const trace = a?.files.find((f) => f.path === chosen)?.trace;
  const lit = React.useMemo(
    () => (trace ? [trace[0].source.id, ...trace.map((h) => h.target.id)] : []),
    [trace],
  );
  const picture = React.useMemo(() => {
    if (!a) return undefined;
    const broken = new Set<string>();
    const lines = new Map<string, Hop>();
    for (const t of [...a.files, ...a.workflows].map((f) => f.trace))
      for (const h of t) {
        if (h.broken) broken.add(h.source.id + ">" + h.target.id);
        if (!lines.has(h.target.id)) lines.set(h.target.id, h);
      }
    return {
      graph: { nodes: a.picture.nodes, edges: a.picture.edges, tiers: {} },
      lookup: new Map(a.picture.nodes.map((n) => [n.id, n])),
      broken,
      lines,
    };
  }, [a]);
  function fromGraph(id: string) {
    const n = picture?.lookup.get(id);
    if (!n?.path) return;
    const at = picture!.lines.get(id);
    if (a!.files.some((f) => f.path === n.path)) setChosen(n.path);
    void go(at?.path ?? n.path, at?.line ?? n.start_line ?? 1, at?.version);
  }
  const marks = React.useMemo(() => {
    const wrong = (syntax?.errors ?? [])
      .filter((e) => e.path === current)
      .map((e) => ({ line: e.line, text: e.text, tone: "danger" as const }));
    if (!a || stale) return wrong;
    const changedHere = a.edits.some((e) => e.path === current);
    return [
      ...wrong,
      ...a.breaks
        // A line of the original may be another one in the draft.
        .filter(
          (b) => b.path === current && (b.version === "draft" || !changedHere),
        )
        .map((b) => ({ line: b.line, text: b.text, tone: "danger" as const })),
    ];
  }, [a, stale, current, syntax]);

  // Keeping the result ----------------------------------------------------
  const [asked, ask] = React.useState<"save" | "reset" | "">("");
  const [working, setWorking] = React.useState("");
  const [kept, setKept] = React.useState<Schemas["Saved"]>();
  const [versions, setVersions] = React.useState<Schemas["Version"][]>([]);
  const listVersions = () =>
    api
      .GET("/repos/{repo}/versions", { params: { path: { repo } } })
      .then((r) => setVersions(r.data ?? []))
      .catch(() => {});
  React.useEffect(() => void listVersions(), [repo]);
  async function patch(address: "drafts" | "version", id = repo) {
    setProblem("");
    const r = await (
      address === "drafts"
        ? fetch("/api/drafts/patch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(drafts.body("")),
          })
        : fetch(`/api/repos/${id}/patch`)
    ).catch(() => undefined);
    if (r?.ok)
      download(
        await r.text(),
        (versions.find((v) => v.id === id)?.name ?? name) + ".patch",
      );
    else
      setProblem(
        reason(
          await r?.json().catch(() => ({})),
          "The patch could not be made.",
        ),
      );
  }
  /** Somebody saved a newer version after these edits began. */
  const [newer, setNewer] = React.useState<Newer>();
  async function save(how: "" | "merge" | "apart" = "") {
    ask("");
    setNewer(undefined);
    setWorking("Saving a new version…");
    setProblem("");
    const { data, error } = await api
      .POST("/drafts/save", { body: { ...drafts.body(""), how } })
      .catch((e) => ({ data: undefined, error: { detail: String(e) } }));
    if (data) {
      setKept(data);
      await Promise.all([saved(), listVersions()]);
    } else {
      const { detail } = (error ?? {}) as { detail?: Newer };
      if (detail?.newest) setNewer(detail);
      else setProblem(reason(error, "The version could not be saved."));
    }
    setWorking("");
  }
  const discard = (f: OpenFile) =>
    drafts.discard(f).catch((e) => setProblem(e.message));

  // The example -----------------------------------------------------------
  const text = (path: string) => drafts.files.get(path)?.model.getValue() ?? "";
  const doneIn = (x: (typeof EXAMPLES)[number]) =>
    x.steps.map((s) =>
      s.edits.every(([path, , to]) => text(path).includes(to)),
    );
  const [picked, pickExample] = React.useState("");
  React.useEffect(() => {
    if (start) pickExample(start.name);
  }, [start]);
  // After a reload, the one whose edits are still here.
  const example =
    examples.find((x) => x.name === picked) ??
    examples.find((x) => doneIn(x)[0]) ??
    examples[0];
  const done = example ? doneIn(example) : [];
  const step = done.findIndex((d) => !d);
  async function demonstrate(n: number) {
    setProblem("");
    try {
      const changed = new Map<OpenFile, string>();
      const { edits } = example.steps[n];
      for (const [path, from, to] of edits) {
        const f = await drafts.open(path);
        const now = changed.get(f) ?? f.model.getValue();
        if (!now.includes(from) && !now.includes(to))
          throw Error("Reset all first: " + path + " was edited by hand.");
        changed.set(
          f,
          now.replace(from, () => to),
        );
      }
      for (const [f, now] of changed) drafts.write(f, now);
      const [path, , to] = edits[0];
      const line = text(path).split(to)[0].split("\n").length;
      await go(path, line);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    }
  }

  const [adding, setAdding] = React.useState("");
  const [split, setSplit] = React.useState(56);
  const { status, says } = progress({
    edited: edited.length,
    auto,
    busy,
    failed,
    answer: stale ? undefined : a,
    syntax,
  });
  const keep = (
    <section className="bench-keep">
      <h3>Keep these edits</h3>
      <div className="bench-actions">
        <button disabled={!edited.length} onClick={() => patch("drafts")}>
          <Icon name="download" size={14} /> Download patch
        </button>
        <button
          disabled={!edited.length || !!working}
          onClick={() => ask(asked === "save" ? "" : "save")}
        >
          Save as new version
        </button>
      </div>
      {asked === "save" && edited.length > 0 && (
        <p className="bench-ask">
          <span>
            Save {edited.length} edited {edited.length === 1 ? "file" : "files"}{" "}
            as a new version of {name}? The original stays as it is, and nothing
            is sent to GitHub.
            {a && !stale && a.breaks.length > 0 && (
              <b> {a.breaks.length} uses no longer work in it.</b>
            )}
          </span>
          <button className="primary" onClick={() => save()}>
            Save version
          </button>
          <button onClick={() => ask("")}>Cancel</button>
        </p>
      )}
      {newer && (
        <p className="bench-ask" role="alert">
          <span>{newer.message} Your edits are still here.</span>
          <button onClick={() => openProject(newer.newest)}>
            Look at {newer.name}
          </button>
          {newer.files.length === 0 && (
            <button className="primary" onClick={() => save("merge")}>
              Save on top of it
            </button>
          )}
          <button onClick={() => save("apart")}>
            Save without its changes
          </button>
          <button onClick={() => setNewer(undefined)}>Cancel</button>
        </p>
      )}
      {working && <p role="status">{working}</p>}
      {kept && (
        <p className="bench-ask" role="status">
          <span>
            Saved as <b>{kept.name}</b>. The original is unchanged, and your
            drafts are still here.
          </span>
          <button className="primary" onClick={() => openProject(kept.id)}>
            Open {kept.name}
          </button>
        </p>
      )}
      {versions.length > 1 && (
        <>
          <h4>Versions of this project</h4>
          <ul className="plain versions">
            {versions.map((v) => (
              <li key={v.id}>
                <span>
                  <b>{v.name}</b>{" "}
                  <small>
                    {v.saved
                      ? new Date(v.saved).toLocaleString()
                      : "the original"}
                  </small>
                </span>
                {v.saved && (
                  <button onClick={() => patch("version", v.id)}>Patch</button>
                )}
                {v.id === repo ? (
                  <i className="tag">Open now</i>
                ) : (
                  <button onClick={() => openProject(v.id)}>Open</button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
  const unread = stale && errors.length > 0;
  const rules = (
    <section
      id="area-rules"
      className={stale ? "report-stale" : undefined}
      aria-label="Static analysis"
      aria-busy={busy}
    >
      <h3>Static analysis</h3>
      <p className="fine">
        Fixed rules looked it up in the code, without AI
        {a?.measured === "part" && `. About ${names(a.covers ?? [])} only`}.
      </p>
      {a && result ? (
        <Earlier
          hide={unread}
          says={`Last readable version of your draft, revision ${result.tick}`}
        >
          <Findings
            a={a}
            before={result.before}
            past={past}
            chosen={chosen}
            choose={setChosen}
            go={go}
            model={model}
            told={told}
            asking={asking}
            ask={explain}
            use={use}
          />
        </Earlier>
      ) : (
        <p>
          {failed
            ? "It failed, so nothing is known from it."
            : auto || busy
              ? "Checking your edit…"
              : "Press “Analyze changes” to have it checked."}
        </p>
      )}
    </section>
  );
  /** The details of an edit, each in a column of its own as soon as there is room. */
  const results = (parts: Parts) => (
    <div className="bench-results">
      <nav className="results-bar" aria-label="Results in detail">
        <b>Results in detail</b>
        <Jump to="area-ai">AI answer</Jump>
        <Jump to="area-rules">Static analysis</Jump>
        <Jump to="area-compared">Compared</Jump>
        <Jump to="area-conclusion">Conclusion</Jump>
        {a && !unread && <Jump to="area-report">Full report</Jump>}
        <Jump to="area-keep">Keep the edits</Jump>
        <Jump to="area-code">Back to the code</Jump>
      </nav>
      <div className="results-columns">
        {parts.answer}
        {rules}
        {parts.compared}
      </div>
      <div id="area-conclusion">{parts.conclusion}</div>
      {a && !unread && (
        <div id="area-report" className={stale ? "report-stale" : undefined}>
          <FullReport a={a} repo={repo} open={fromGraph} />
        </div>
      )}
      <div id="area-keep">{keep}</div>
    </div>
  );
  return (
    <Detect
      drafts={drafts}
      go={go}
      found={setByModel}
      syntax={syntax}
      learn={learn}
      use={use}
      a={stale ? undefined : a}
      unread={failed}
      waits={!auto && !busy}
      layout={(parts) => (
        <div
          ref={bench}
          className="bench impact"
          style={{ "--split": split + "%" } as React.CSSProperties}
        >
          <div
            id="area-code"
            className={"bench-screen" + (edited.length ? " more" : "")}
          >
            {example && (
              <div
                className="bench-demo"
                role="group"
                aria-label="Guided example"
              >
                <b>Try it</b>
                {examples.length > 1 && (
                  <select
                    aria-label="Example"
                    value={example.name}
                    onChange={(e) => pickExample(e.target.value)}
                  >
                    {examples.map((x) => (
                      <option key={x.name}>{x.name}</option>
                    ))}
                  </select>
                )}
                {example.steps.map((s, i) => (
                  <button
                    key={s.title}
                    aria-pressed={done[i]}
                    disabled={step !== i}
                    onClick={() => demonstrate(i)}
                  >
                    {i + 1}. {s.title}
                  </button>
                ))}
                <span role="status">
                  {step === 0
                    ? example.about
                    : example.steps[(step < 0 ? done.length : step) - 1].told}
                </span>
              </div>
            )}
            <DiskBar
              drafts={drafts}
              paths={files}
              first={landmark}
              show={(path) => void go(path)}
              fail={setProblem}
            />
            {problem && (
              <p className="bench-alert" role="alert">
                <Icon name="alert" size={16} />
                <span>{problem}</span>
                <button aria-label="Dismiss" onClick={() => setProblem("")}>
                  <Icon name="close" size={14} />
                </button>
              </p>
            )}
            {drafts.unstored && (
              <p className="bench-alert soft" role="alert">
                <Icon name="alert" size={16} />
                <span>
                  This browser has no room to store your drafts. They last until
                  you close or reload the page: download the patch to keep them.
                </span>
              </p>
            )}
            <div className="bench-main">
              <div className="bench-left">
                <div
                  className="bench-files"
                  role="tablist"
                  aria-label="Open files"
                >
                  {[...drafts.files.values()].map((f) => (
                    <span key={f.path} className="bench-file">
                      <button
                        role="tab"
                        aria-selected={f.path === current}
                        title={f.path}
                        onClick={() => setCurrent(f.path)}
                      >
                        {drafts.differs(f) && <i aria-label="Edited">●</i>}
                        {f.path.split("/").pop()}
                      </button>
                      {!drafts.differs(f) && (
                        <button
                          aria-label={"Close " + f.path}
                          onClick={() => {
                            drafts.close(f);
                            if (f.path === current)
                              setCurrent([...drafts.files.keys()][0] ?? "");
                          }}
                        >
                          ×
                        </button>
                      )}
                    </span>
                  ))}
                  <input
                    type="search"
                    list="bench-paths"
                    aria-label="Open another file"
                    placeholder="+ Open a file"
                    value={adding}
                    onChange={(e) => {
                      setAdding(e.target.value);
                      if (files.includes(e.target.value)) {
                        void go(e.target.value);
                        setAdding("");
                      }
                    }}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" || !adding.trim()) return;
                      const found = files.find((p) =>
                        p.toLowerCase().includes(adding.trim().toLowerCase()),
                      );
                      if (found) {
                        void go(found);
                        setAdding("");
                      } else setProblem("No file here is called that.");
                    }}
                  />
                  <datalist id="bench-paths">
                    {files.map((p) => (
                      <option key={p} value={p} />
                    ))}
                  </datalist>
                </div>
                <div className="bench-tools">
                  <code title={current}>{current || "No file open"}</code>
                  <button
                    disabled={!file}
                    onClick={() => editor.current?.undo()}
                  >
                    Undo
                  </button>
                  <button
                    disabled={!file}
                    onClick={() => editor.current?.redo()}
                  >
                    Redo
                  </button>
                  <button
                    aria-pressed={compare}
                    disabled={!file}
                    title="Show the original beside your draft"
                    onClick={() => {
                      peeked.current = false;
                      setCompare(!compare);
                    }}
                  >
                    Compare
                  </button>
                  <button
                    disabled={!file || !drafts.unsaved(file)}
                    title={
                      file?.disk === undefined
                        ? "Put back the original of this file. Undo brings your draft back."
                        : "Put back the file as it is in your folder. Undo brings your draft back."
                    }
                    onClick={() => file && discard(file)}
                  >
                    Reset file
                  </button>
                  <button
                    disabled={!edited.length}
                    title="Put back the original of every edited file"
                    onClick={() => ask(asked === "reset" ? "" : "reset")}
                  >
                    Reset all{edited.length > 0 && ` (${edited.length})`}
                  </button>
                </div>
                {asked === "reset" && edited.length > 0 && (
                  <p className="bench-ask">
                    <span>
                      Put back the original of{" "}
                      {edited.map((f) => f.path.split("/").pop()).join(", ")}?
                    </span>
                    <button
                      className="primary"
                      onClick={() => {
                        ask("");
                        edited.forEach(discard);
                      }}
                    >
                      Reset all
                    </button>
                    <button onClick={() => ask("")}>Cancel</button>
                  </p>
                )}
                {file?.clash !== undefined && (
                  <p className="bench-alert soft" role="alert">
                    <Icon name="alert" size={16} />
                    <span>
                      Another program saved this file while you were editing it
                      here.
                    </span>
                    <button onClick={() => drafts.settle(file, true)}>
                      Keep my edits
                    </button>
                    <button onClick={() => drafts.settle(file, false)}>
                      Take the saved file
                    </button>
                  </p>
                )}
                {compare && file?.ahead && (
                  <p className="bench-alert soft" role="status">
                    <Icon name="alert" size={16} />
                    <span>
                      Your file already differed from the project when you
                      opened the folder, and the project’s text is not available
                      here. The left side is your file as it was then.
                    </span>
                  </p>
                )}
                {file?.outdated && (
                  <p className="bench-alert soft" role="alert">
                    <Icon name="alert" size={16} />
                    <span>
                      This file changed in the project after you began to edit
                      it. Reset the file to get the new text, or copy your edits
                      first.
                    </span>
                  </p>
                )}
                <EditorPane
                  ref={editor}
                  file={file}
                  compare={compare}
                  reveal={reveal}
                  marks={marks}
                />
                {a && picture && a.report.impact.changed.length > 0 && (
                  <LowerPanel
                    title="How the effect spreads"
                    className={"bench-map" + (stale ? " report-stale" : "")}
                  >
                    {stale && errors.length > 0 && (
                      <p className="fine">
                        From an earlier version of your draft, revision{" "}
                        {result.tick}
                      </p>
                    )}
                    {a.measured === "part" && (
                      <p className="fine">
                        Incomplete: what follows from the edits to{" "}
                        {names(a.covers ?? [])} only
                      </p>
                    )}
                    <ImpactMap
                      result={a.report.impact}
                      name={name}
                      subject={a.report.subject}
                      graph={picture.graph}
                      lookup={picture.lookup}
                      pick={fromGraph}
                      analyse={fromGraph}
                      spread={{ broken: picture.broken, lit }}
                    />
                  </LowerPanel>
                )}
              </div>
              <div
                className="bench-grip"
                role="separator"
                tabIndex={0}
                aria-label="Resize the editor"
                aria-orientation="vertical"
                aria-valuemin={30}
                aria-valuemax={75}
                aria-valuenow={Math.round(split)}
                onPointerDown={(e) => {
                  e.preventDefault();
                  e.currentTarget.setPointerCapture(e.pointerId);
                }}
                onPointerMove={(e) => {
                  if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
                  const box =
                    e.currentTarget.parentElement!.getBoundingClientRect();
                  const at = (100 * (e.clientX - box.left)) / box.width;
                  setSplit(Math.max(30, Math.min(75, at)));
                }}
                onKeyDown={(e) => {
                  const by = { ArrowLeft: -2, ArrowRight: 2 }[e.key];
                  if (by) setSplit((s) => Math.max(30, Math.min(75, s + by)));
                }}
              />
              <div
                className="bench-right"
                aria-label="What the edits could affect"
              >
                <div className="bench-state">
                  <span
                    role="status"
                    className={
                      status === "checking"
                        ? "busy"
                        : status === "none" || status === "complete"
                          ? ""
                          : "stale"
                    }
                  >
                    <b>Static preview:</b> {says}
                    {status === "complete" && result && (
                      <small title="From sending the edits to having the answer">
                        {" "}
                        · answered in {duration(result.took)}
                      </small>
                    )}
                  </span>
                  <label title="Check the edits each time you pause typing">
                    <input
                      type="checkbox"
                      checked={auto}
                      onChange={(e) => {
                        setAuto(e.target.checked);
                        setSlow(0);
                      }}
                    />
                    While I type
                  </label>
                  <button
                    className="primary"
                    disabled={!edited.length || busy}
                    onClick={analyze}
                  >
                    Analyze changes
                  </button>
                </div>
                {parts.summary}
                {errors.length > 0 && (
                  <Broken syntax={syntax!} go={go}>
                    <Stops
                      a={stale ? undefined : a}
                      syntax={syntax!}
                      edited={edited.length}
                    />
                  </Broken>
                )}
                {rechecking && (
                  <p className="bench-alert soft" role="status">
                    <Icon name="history" size={16} />
                    <span>Checking the syntax of your last edit…</span>
                  </p>
                )}
                {slow > 0 && !auto && (
                  <p className="fine">
                    Checking this project took {Math.round(slow / 1000)}{" "}
                    seconds, so it now waits until you press “Analyze changes”.
                  </p>
                )}
                {failed && (
                  <p className="bench-alert" role="alert">
                    <Icon name="alert" size={16} />
                    <span>
                      {failed}
                      {result && " The results are about an earlier edit."}
                    </span>
                  </p>
                )}
                {stale && !failed && !errors.length && (
                  <p className="bench-alert soft">
                    <Icon name="history" size={16} />
                    <span>
                      Out of date: this is about the text before your last edit.
                      {!auto && " Press “Analyze changes”."}
                    </span>
                  </p>
                )}
                {!result && !failed && (
                  <div className="bench-empty">
                    <h3>Edit the code on the left</h3>
                    <p>
                      When you pause, this side shows what the edit could
                      affect, why, and which tests to run first. Nothing is
                      saved until you say so, and your files on GitHub are never
                      changed.
                    </p>
                    {file && !edited.length && (
                      <Calls repo={repo} path={file.path} go={go} />
                    )}
                  </div>
                )}
                {!edited.length && keep}
              </div>
            </div>
          </div>
          {edited.length > 0 && results(parts)}
        </div>
      )}
    />
  );
}

/** The Change Report of the same edits, for whoever wants all of it. */
function FullReport({
  a,
  repo,
  open,
}: {
  a: Analysis;
  repo: string;
  open: (id: string) => void;
}) {
  const [shown, show] = React.useState(false);
  if (!a.changes.length && !a.breaks.length) return null;
  // Its numbers would all be about code that nobody can read.
  if (a.measured === "none") return null;
  return (
    <details
      className="bench-full"
      onToggle={(e) => show(e.currentTarget.open)}
    >
      <summary>
        Full change report: rules, checks and design
        {a.measured === "part" && `, about ${names(a.covers ?? [])} only`}
      </summary>
      {shown && (
        <ChangeReport
          repo={repo}
          report={a.report}
          example={false}
          open={(id) => (open(id), true)}
          openCode={open}
        />
      )}
    </details>
  );
}
