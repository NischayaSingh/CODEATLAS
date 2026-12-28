import React from "react";
import { Icon } from "../../components/Icons";
import { api, type Atlas } from "../../lib/client";
import type { components } from "../../api/schema";
import type { Story } from "../../city/CityStage";
import { draftsOf, type OpenFile } from "../../lib/drafts";
import { hotspots } from "./ChangePicker";
import ChangeReport from "./ChangeReport";
import DiskBar from "./DiskBar";
import EditorPane, { type EditorHandle, type Reveal } from "./EditorPane";
import Findings, { type Analysis } from "./Findings";
import ImpactMap from "./ImpactMap";
import { DEMO, DEMO_FILES } from "./demo";
import "./impact-view.css";
import "./workbench.css";

type Schemas = components["schemas"];
/** How long typing has to pause before the drafts are checked. */
const PAUSE = 900;
/** Longer than this, and checking waits to be asked. */
const SLOW = 5000;
const page = crypto.randomUUID();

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
}: {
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
  const [reveal, setReveal] = React.useState<Reveal>();
  const [problem, setProblem] = React.useState("");
  const editor = React.useRef<EditorHandle>(null);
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

  const landmark = React.useMemo(
    () =>
      DEMO_FILES.every((p) => files.includes(p))
        ? DEMO_FILES[0]
        : (hotspots(graph)[0]?.path ?? files[0]),
    [graph, files],
  );

  const go = React.useCallback(
    async (path: string, line?: number) => {
      setProblem("");
      try {
        await drafts.open(path);
        setCurrent(path);
        if (line)
          setReveal((r) => ({ path, line, count: (r?.count ?? 0) + 1 }));
      } catch (e) {
        setProblem(e instanceof Error ? e.message : String(e));
      }
    },
    [drafts],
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
  const [result, setResult] = React.useState<{
    data: Analysis;
    /** Which edits it is about. */
    tick: number;
  }>();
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

  const analyze = React.useCallback(async () => {
    running.current?.abort();
    const asked = drafts.body(page);
    const about = drafts.tick;
    if (!asked.files.length) {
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
      setResult({ data, tick: about });
      setTold(undefined);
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
  }, [drafts]);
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

  const [model, setModel] = React.useState("");
  React.useEffect(() => {
    api
      .GET("/drafts/assistant")
      .then((r) => setModel(r.data?.model ?? ""))
      .catch(() => {});
  }, []);
  async function explain() {
    setAsking(true);
    const about = drafts.tick;
    const { data, error } = await api
      .POST("/drafts/explain", {
        body: { ...drafts.body(""), consent: true },
      })
      .catch((e) => ({ data: undefined, error: { detail: String(e) } }));
    setAsking(false);
    if (about !== drafts.tick) return;
    if (data) setTold(data);
    else setFailed(reason(error, "The explanation failed."));
  }

  // One file is looked at in the list, the graph and the editor at once.
  const [chosen, setChosen] = React.useState("");
  const a = result?.data;
  const trace = a?.files.find((f) => f.path === chosen)?.trace;
  const lit = React.useMemo(
    () => (trace ? [trace[0].source.id, ...trace.map((h) => h.target.id)] : []),
    [trace],
  );
  const picture = React.useMemo(() => {
    if (!a) return undefined;
    const broken = new Set<string>();
    const lines = new Map<string, { path: string; line: number }>();
    for (const t of [...a.files, ...a.workflows].map((f) => f.trace))
      for (const h of t) {
        if (h.broken) broken.add(h.source.id + ">" + h.target.id);
        if (!lines.has(h.target.id))
          lines.set(h.target.id, { path: h.path!, line: h.line! });
      }
    return {
      graph: { nodes: a.picture.nodes, edges: a.picture.edges },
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
    void go(at?.path ?? n.path, at?.line ?? n.start_line ?? 1);
  }
  const marks = React.useMemo(() => {
    if (!a || stale) return [];
    return [
      ...a.edits
        .filter((e) => e.problem && e.path === current)
        .map((e) => ({
          line: e.problem_line!,
          text: e.problem!,
          tone: "danger" as const,
        })),
      ...a.breaks
        .filter((b) => b.path === current)
        .map((b) => ({ line: b.line, text: b.text, tone: "danger" as const })),
    ];
  }, [a, stale, current]);

  // Keeping the result ----------------------------------------------------
  const [asked, ask] = React.useState<"save" | "discard" | "">("");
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
  const demo = DEMO_FILES.every((p) => files.includes(p));
  const text = (path: string) => drafts.files.get(path)?.model.getValue() ?? "";
  const done = demo
    ? DEMO.map((s) => s.edits.every(([path, , to]) => text(path).includes(to)))
    : [];
  const step = done.findIndex((d) => !d);
  async function demonstrate(n: number) {
    setProblem("");
    try {
      const changed = new Map<OpenFile, string>();
      for (const [path, from, to] of DEMO[n].edits) {
        const f = await drafts.open(path);
        const now = changed.get(f) ?? f.model.getValue();
        if (!now.includes(from) && !now.includes(to))
          throw Error("Start over first: " + path + " was edited by hand.");
        changed.set(
          f,
          now.replace(from, () => to),
        );
      }
      for (const [f, now] of changed) drafts.write(f, now);
      setCurrent(DEMO[n].edits[0][0]);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    }
  }

  const [adding, setAdding] = React.useState("");
  const [split, setSplit] = React.useState(56);
  const state = busy
    ? "Checking your edits…"
    : failed
      ? "Not checked"
      : !edited.length
        ? "No edits yet"
        : stale || !result
          ? auto
            ? "Waiting for you to pause…"
            : "Out of date"
          : `Up to date`;
  return (
    <div
      className="bench impact"
      style={{ "--split": split + "%" } as React.CSSProperties}
    >
      {demo && (
        <div className="bench-demo" role="group" aria-label="Guided example">
          <b>Try it</b>
          {DEMO.map((s, i) => (
            <button
              key={s.title}
              aria-pressed={done[i]}
              disabled={step !== i}
              onClick={() => demonstrate(i)}
            >
              {i + 1}. {s.title}
            </button>
          ))}
          <button
            disabled={!edited.length}
            onClick={() => edited.forEach(discard)}
          >
            Start over
          </button>
          <span role="status">
            {step === 0
              ? "Three steps: change calculate_total(), fix what it breaks, and watch the risk move."
              : DEMO[(step < 0 ? DEMO.length : step) - 1].told}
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
            This browser has no room to store your drafts. They last until you
            close or reload the page: download the patch to keep them.
          </span>
        </p>
      )}
      <div className="bench-main">
        <div className="bench-left">
          <div className="bench-files" role="tablist" aria-label="Open files">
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
            <button disabled={!file} onClick={() => editor.current?.undo()}>
              Undo
            </button>
            <button disabled={!file} onClick={() => editor.current?.redo()}>
              Redo
            </button>
            <button
              aria-pressed={compare}
              disabled={!file}
              title="Show the original beside your draft"
              onClick={() => setCompare(!compare)}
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
              Discard draft
            </button>
          </div>
          {file?.clash !== undefined && (
            <p className="bench-alert soft" role="alert">
              <Icon name="alert" size={16} />
              <span>
                Another program saved this file while you were editing it here.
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
                Your file already differed from the project when you opened the
                folder, and the project’s text is not available here. The left
                side is your file as it was then.
              </span>
            </p>
          )}
          {file?.outdated && (
            <p className="bench-alert soft" role="alert">
              <Icon name="alert" size={16} />
              <span>
                This file changed in the project after you began to edit it.
                Discard the draft to get the new text, or copy your edits first.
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
            <div className={"bench-map" + (stale ? " report-stale" : "")}>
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
            </div>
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
            const box = e.currentTarget.parentElement!.getBoundingClientRect();
            const at = (100 * (e.clientX - box.left)) / box.width;
            setSplit(Math.max(30, Math.min(75, at)));
          }}
          onKeyDown={(e) => {
            const by = { ArrowLeft: -2, ArrowRight: 2 }[e.key];
            if (by) setSplit((s) => Math.max(30, Math.min(75, s + by)));
          }}
        />
        <div className="bench-right" aria-label="What the edits could affect">
          <div className="bench-state">
            <span
              role="status"
              className={busy ? "busy" : stale || failed ? "stale" : ""}
            >
              {state}
              {!busy && result && !stale && !failed && (
                <small>
                  {" "}
                  ·{" "}
                  {result.data.seconds! < 0.1
                    ? "under 0.1"
                    : result.data.seconds!.toFixed(1)}{" "}
                  s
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
          {slow > 0 && !auto && (
            <p className="fine">
              Checking this project took {Math.round(slow / 1000)} seconds, so
              it now waits until you press “Analyze changes”.
            </p>
          )}
          {failed && (
            <p className="bench-alert" role="alert">
              <Icon name="alert" size={16} />
              <span>
                {failed}
                {result && " The result below is about an earlier edit."}
              </span>
            </p>
          )}
          {stale && !failed && (
            <p className="bench-alert soft">
              <Icon name="history" size={16} />
              <span>
                Out of date: you edited after this was checked.
                {!auto && " Press “Analyze changes”."}
              </span>
            </p>
          )}
          {!result && !failed && (
            <div className="bench-empty">
              <h3>Edit the code on the left</h3>
              <p>
                When you pause, this side shows what the edit could affect, why,
                and which tests to run first. Nothing is saved until you say so,
                and nothing is ever sent to GitHub.
              </p>
            </div>
          )}
          {a && (
            <div
              className={"bench-findings" + (stale ? " report-stale" : "")}
              aria-busy={busy}
            >
              <Findings
                a={a}
                past={past}
                chosen={chosen}
                choose={setChosen}
                go={go}
                model={model}
                told={told}
                asking={asking}
                ask={explain}
              />
              <FullReport a={a} repo={repo} open={fromGraph} />
            </div>
          )}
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
              <button
                disabled={!edited.length}
                onClick={() => ask(asked === "discard" ? "" : "discard")}
              >
                Discard all
              </button>
            </div>
            {asked === "save" && edited.length > 0 && (
              <p className="bench-ask">
                <span>
                  Save {edited.length} edited{" "}
                  {edited.length === 1 ? "file" : "files"} as a new version of{" "}
                  {name}? The original stays as it is, and nothing is sent to
                  GitHub.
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
            {asked === "discard" && edited.length > 0 && (
              <p className="bench-ask">
                <span>
                  Put back the original of {edited.length}{" "}
                  {edited.length === 1 ? "file" : "files"}?
                </span>
                <button
                  className="primary"
                  onClick={() => {
                    ask("");
                    edited.forEach(discard);
                  }}
                >
                  Discard all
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
                  Saved as <b>{kept.name}</b>. The original is unchanged, and
                  your drafts are still here.
                </span>
                <button
                  className="primary"
                  onClick={() => openProject(kept.id)}
                >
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
                        <button onClick={() => patch("version", v.id)}>
                          Patch
                        </button>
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
        </div>
      </div>
    </div>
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
  return (
    <details
      className="bench-full"
      onToggle={(e) => show(e.currentTarget.open)}
    >
      <summary>Full change report: rules, checks and design</summary>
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
