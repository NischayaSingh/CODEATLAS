import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Modernize, ExportMenu, Tour } from "./Extras";
import Time from "./Time";
import Copilot from "./Copilot";
import Routing from "./Routing";
import type { components } from "./api/schema";
import Trust from "./Trust";
import MapView from "./Map";
import { api, type Atlas, type Node } from "./client";
import "./style.css";

const Diagram = React.lazy(() => import("./Diagram"));
const Source = React.lazy(() => import("./Source"));
function App() {
  const [repos, setRepos] = useState<{ id: string; name: string }[]>([]),
    [repo, setRepo] = useState(""),
    [level, setLevel] = useState(0),
    [graph, setGraph] = useState<Atlas>(),
    [atlas, setAtlas] = useState<Atlas>(),
    [id, select] = useState(""),
    [error, fail] = useState(""),
    [query, search] = useState(""),
    [adding, add] = useState(false),
    [path, setPath] = useState(""),
    [busy, wait] = useState(false);
  const [watch, setWatch] = useState(false),
    [liveStatus, setLiveStatus] = useState("");
  useEffect(() => {
    if (!watch || !repo) return;
    const socket = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/ws/repos/" +
        repo,
    );
    socket.onopen = () => setLiveStatus("Watching files");
    socket.onmessage = (e) => {
      const delta = JSON.parse(e.data);
      setLiveStatus(
        delta.added.length + " added · " + delta.removed.length + " removed",
      );
      refresh((v) => v + 1);
    };
    socket.onerror = () => setLiveStatus("Watch unavailable");
    return () => socket.close();
  }, [watch, repo]);
  const [revision, refresh] = useState(0);
  const [view, setView] = useState("Atlas"),
    [line, setLine] = useState<number>();
  const [lit, highlight] = useState<string[]>([]);
  const [lens, setLens] = useState("domain"),
    [values, setValues] = useState<Record<string, string | number>>({});
  useEffect(() => {
    let live = true;
    if (repo)
      api
        .GET("/lenses/{name}", {
          params: { path: { name: lens }, query: { repo } },
        })
        .then((r) => live && setValues(r.data ?? {}));
    return () => {
      live = false;
    };
  }, [repo, lens, revision]);
  const upload = React.useRef<HTMLInputElement>(null);
  const input = React.useRef<HTMLInputElement>(null);
  useEffect(() => {
    api
      .GET("/repos")
      .then((r) => {
        setRepos(r.data ?? []);
        setRepo(
          r.data?.find((x) => x.name === "tutorial")?.id ??
            r.data?.[0]?.id ??
            "",
        );
      })
      .catch((e) => fail(String(e)));
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    let live = true;
    setGraph(undefined);
    if (!repo) return;

    if (repo)
      api
        .GET("/repos/{repo}/graph", { params: { path: { repo } } })
        .then((r) => {
          if (live) setGraph(r.data);
        })
        .catch((e) => live && fail(String(e)));
    return () => {
      live = false;
    };
  }, [repo, revision]);
  useEffect(() => {
    let live = true;
    setAtlas(undefined);
    if (repo)
      api
        .GET("/repos/{repo}/atlas", {
          params: { path: { repo }, query: { level } },
        })
        .then((r) => {
          if (live) setAtlas(r.data);
        })
        .catch((e) => live && fail(String(e)));
    return () => {
      live = false;
    };
  }, [repo, level, revision]);
  useEffect(() => {
    select("");
    highlight([]);
    setLine(undefined);
    search("");
  }, [repo]);
  const node = graph?.nodes.find((n) => n.id === id);
  const pick = (n: Node) => {
    select(n.id);
    setLine(undefined);
  };
  const childIds = new Set(
    id ? graph?.nodes.filter((n) => n.parent_id === id).map((n) => n.id) : [],
  );
  const matches = (graph?.nodes ?? [])
    .filter((n) =>
      query
        ? n.qualname.toLowerCase().includes(query.toLowerCase())
        : childIds.size
          ? childIds.has(n.id)
          : n.kind === "domain" || n.is_entry_point,
    )
    .slice(0, 80);
  async function ingest(e: React.FormEvent) {
    e.preventDefault();
    wait(true);
    fail("");
    try {
      const file = upload.current?.files?.[0];
      let job: components["schemas"]["Job"];
      if (file) {
        const form = new FormData();
        form.append("file", file);
        const response = await fetch("/api/repos/upload", {
          method: "POST",
          body: form,
        });
        if (!response.ok) throw Error("Upload failed");
        job = await response.json();
      } else {
        const r = await api.POST("/repos", {
          body: path.startsWith("https://")
            ? { url: path, path: "" }
            : { path, url: "" },
        });
        if (!r.data) throw Error(JSON.stringify(r.error));
        job = r.data;
      }
      while (job.state !== "done" && job.state !== "failed") {
        await new Promise((r) => setTimeout(r, 300));
        const r = await api.GET("/jobs/{key}", {
          params: { path: { key: job.id } },
        });
        if (!r.data) throw Error("Index job unavailable");
        job = r.data;
      }
      if (job.state === "failed") throw Error(job.message);
      const list = await api.GET("/repos");
      setRepos(list.data ?? []);
      setRepo(job.repo);
      refresh((v) => v + 1);
      add(false);
    } catch (e) {
      fail(String(e));
    } finally {
      wait(false);
    }
  }
  const crumbs: Node[] = [];
  let parent = node;
  while (parent) {
    crumbs.unshift(parent);
    parent = graph?.nodes.find((n) => n.id === parent!.parent_id);
  }
  return (
    <>
      <header>
        <b className="brand">⌖</b> CodeAtlas <small> /　Workspace</small>
        <div className="spacer" />
        <ExportMenu repo={repo} level={level} />
        <select
          aria-label="Repository"
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
        >
          {repos.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
        <button onClick={() => add(!adding)}>＋ Index repository</button>
        <button
          onClick={() => document.body.classList.toggle("light")}
          aria-label="Toggle theme"
        >
          ◐
        </button>
      </header>
      {adding && (
        <form onSubmit={ingest}>
          <label>
            Repository path or HTTPS Git URL{" "}
            <input
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="/path/to/repository"
            />
          </label>
          <input
            ref={upload}
            type="file"
            accept=".zip"
            aria-label="Upload ZIP repository"
          />
          <button disabled={busy}>{busy ? "Indexing…" : "Index"}</button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      <main>
        <aside>
          <h3>Explorer</h3>
          <button onClick={() => setWatch(!watch)} aria-pressed={watch}>
            {watch ? "Stop watching" : "Watch files"}
          </button>
          {watch && <p>{liveStatus}</p>}
          <label>
            X-Ray lens
            <select value={lens} onChange={(e) => setLens(e.target.value)}>
              {[
                "domain",
                "language",
                "layer",
                "complexity",
                "churn_90d",
                "hotspot_score",
                "top_author_share",
                "ghost towns",
                "change coupling",
                "test_refs",
              ].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <input
            ref={input}
            placeholder="Find a symbol　⌘ K"
            aria-label="Search symbols"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <h4>
            {query
              ? "Search results"
              : childIds.size
                ? "Inside selection"
                : "Domains & landmarks"}
          </h4>
          {matches.map((n) => (
            <button className="item" key={n.id} onClick={() => pick(n)}>
              {n.is_entry_point ? "◆" : "◇"}　{n.name}
            </button>
          ))}
        </aside>
        <section>
          <div className="title">
            <div>
              <h4>Workspace / Cartography</h4>
              <h1>{view === "Atlas" ? "Repository atlas" : view}</h1>
            </div>
          </div>
          <nav>
            {[
              "Atlas",
              "Dependencies",
              "Flow",
              "Directions",
              "Impact",
              "Time",
              "Modernize",
              "Trust",
            ].map((v) => (
              <button
                key={v}
                aria-pressed={v === view}
                onClick={() => setView(v)}
              >
                {v}
              </button>
            ))}
          </nav>
          {view === "Trust" ? (
            <Trust repo={repo} />
          ) : view === "Modernize" && graph ? (
            <Modernize
              key={repo}
              repo={repo}
              graph={graph}
              id={id}
              pick={select}
            />
          ) : view === "Time" ? (
            <Time repo={repo} />
          ) : (view === "Directions" || view === "Impact") && graph ? (
            <>
              {lit.length > 0 && atlas && (
                <div className="routeMap">
                  <MapView
                    data={atlas}
                    selected={id}
                    highlighted={lit}
                    values={values}
                    onSelect={pick}
                    level={level}
                    onLevel={setLevel}
                    impactMode={view === "Impact"}
                  />
                </div>
              )}
              <Routing
                key={view + repo}
                graph={graph}
                repo={repo}
                id={id}
                view={view}
                pick={select}
                highlight={(ids) => {
                  highlight(ids);
                  setLevel(3);
                }}
              />
            </>
          ) : view !== "Atlas" ? (
            <React.Suspense fallback={<p>Loading diagram…</p>}>
              <Diagram
                repo={repo}
                id={id}
                view={view}
                onSelect={select}
                onLine={setLine}
              />
            </React.Suspense>
          ) : (
            <>
              <nav>
                {["Continents", "Countries", "Cities", "Streets"].map(
                  (v, i) => (
                    <button
                      aria-pressed={i === level}
                      key={v}
                      onClick={() => setLevel(i)}
                    >
                      {v}
                    </button>
                  ),
                )}
              </nav>
              {atlas?.nodes.length ? (
                <MapView
                  data={atlas}
                  level={level}
                  onLevel={setLevel}
                  selected={id}
                  highlighted={lit}
                  values={values}
                  onSelect={pick}
                  onFlow={(n) => {
                    pick(n);
                    setView("Flow");
                  }}
                />
              ) : (
                <div className="empty">
                  {repo
                    ? atlas
                      ? "No symbols found"
                      : "Loading atlas…"
                    : "Index a repository to explore its source."}
                </div>
              )}
            </>
          )}
          <footer>
            {crumbs.map((n) => (
              <button key={n.id} onClick={() => pick(n)}>
                {n.name}
              </button>
            ))}
          </footer>
          {node?.path && (
            <React.Suspense fallback={<p>Loading source editor…</p>}>
              <Source
                repo={repo}
                node={node}
                line={line}
                graph={graph!}
                onView={(v, n) => {
                  pick(n);
                  setView(v);
                }}
                onSave={() => refresh((v) => v + 1)}
                onLocate={(n) => {
                  pick(n);
                  setLevel(3);
                }}
              />
            </React.Suspense>
          )}
        </section>
        <aside>
          <h3>Inspector</h3>
          {node ? (
            <>
              <h4>{node.kind}</h4>
              <h2>{node.name}</h2>
              <code>{node.path || node.qualname}</code>
              <dl>
                {Object.entries(node.metrics ?? {})
                  .filter(([k]) =>
                    ["sloc", "complexity", "fan_in", "fan_out"].includes(k),
                  )
                  .map(([k, v]) => (
                    <React.Fragment key={k}>
                      <dt>{k.replace("_", " ")}</dt>
                      <dd>{v}</dd>
                    </React.Fragment>
                  ))}
              </dl>
            </>
          ) : (
            <p>Select a territory or symbol to inspect it.</p>
          )}
          <Tour
            key={"tour" + repo}
            repo={repo}
            onStep={(i) => {
              select(i);
              setView("Atlas");
              setLevel(3);
            }}
          />
          <Copilot
            key={repo}
            repo={repo}
            selection={id}
            pick={select}
            highlight={highlight}
          />
        </aside>
      </main>
      <footer className="status">
        {repo ? "●　Indexed workspace" : "○　Workspace ready"}　{" "}
        {graph &&
          graph.nodes.length +
            " symbols　 /　" +
            graph.edges.length +
            " relationships"}
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
