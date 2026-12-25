import { Welcome, firstVisit } from "./components/Welcome";
import { readLink, useHistory } from "./lib/link";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ExportMenu, Tour } from "./components/Extras";
import Modernize from "./views/modernize/Modernize";
import Compare from "./views/history/Compare";
import Time from "./views/history/Time";
import { NodePeek, useNodePeek, type PeekAction } from "./components/NodePeek";
import Copilot from "./components/Copilot";
import Routing from "./views/directions/Routing";
import type { components } from "./api/schema";
import Trust from "./views/trust/Trust";
import { Architecture, RiskBadge } from "./views/architecture/Architecture";
import MapView from "./views/atlas/Map";
import ImpactView from "./views/impact/ImpactView";
import InsightsView from "./views/insights/InsightsView";
import ArchitectureView from "./views/architecture/ArchitectureView";
const Map3D = React.lazy(() => import("./views/map3d/Map3D"));
import { api, type Atlas, type Node } from "./lib/client";
import "./styles/style.css";
import "./styles/workspace.css";
import "./styles/polish.css";
import "./styles/theme.css";

const Diagram = React.lazy(() => import("./views/diagram/Diagram"));
const Source = React.lazy(() => import("./components/Source"));
const lensLabels: Record<string, [string, string]> = {
  domain: ["Domain", "Domain"],
  language: ["Language", "Language"],
  layer: ["Layer", "Layer"],
  complexity: ["Complexity", "Complexity"],
  churn_90d: ["Recent changes", "Changes in the last 90 days"],
  top_author_share: ["Main author share", "Ownership"],
  "change coupling": ["Changes together", "Change coupling"],
  test_refs: ["Test coverage", "References from tests"],
  hotspot_score: ["Risky & often changed", "Hotspot"],
  "ghost towns": ["Unused code", "Dead code"],
};
const metricLabels: Record<string, [string, string]> = {
  sloc: ["Lines of code", "SLOC"],
  complexity: ["Complexity", "Complexity"],
  fan_in: ["Used by", "Fan-in"],
  fan_out: ["Uses", "Fan-out"],
};
const modes = [
  {
    name: "Explore",
    icon: "⌖",
    views: ["Architecture", "3D Map", "Insights", "Dependencies", "Atlas"],
  },
  { name: "Trace", icon: "⇢", views: ["Flow", "Directions"] },
  { name: "Impact", icon: "◎", views: ["Impact"] },
  { name: "History", icon: "◷", views: ["Time", "Compare"] },
  { name: "Modernize", icon: "⚒", views: ["Modernize"] },
  { name: "Trust", icon: "✓", views: ["Trust"] },
];
const compactQuery = window.matchMedia("(width < 1100px)");
function observeHeader(notify: () => void) {
  compactQuery.addEventListener("change", notify);
  return () => compactQuery.removeEventListener("change", notify);
}
function ExplorerRows({
  section,
  nodes,
  selected,
  pick,
}: {
  section: string;
  nodes: Node[];
  selected: string;
  pick: (node: Node) => void;
}) {
  const [filter, setFilter] = useState("");
  const landmarks = section === "Landmarks";
  const matches = landmarks
    ? nodes.filter((n) =>
        (n.name + " " + n.path).toLowerCase().includes(filter.toLowerCase()),
      )
    : nodes;
  function row(n: Node) {
    return (
      <button
        key={n.id}
        className="item explorer-row"
        onClick={() => pick(n)}
        aria-pressed={n.id === selected}
        title={n.qualname || n.name}
      >
        <span aria-hidden="true">
          {n.kind === "domain" ? "◇" : n.is_entry_point ? "⚑" : "·"}
        </span>
        <span>{n.name}</span>
        {!!n.metrics?.fan_in && (
          <small title="Incoming references">{n.metrics.fan_in}</small>
        )}
      </button>
    );
  }
  return (
    <details open>
      <summary>{section}</summary>
      {landmarks && (
        <input
          type="search"
          aria-label="Filter landmarks"
          placeholder="Filter landmarks"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      )}
      {matches.slice(0, landmarks ? 8 : 80).map(row)}
      {landmarks && matches.length > 8 && (
        <details>
          <summary>Show all ({matches.length})</summary>
          {matches.slice(8).map(row)}
        </details>
      )}
    </details>
  );
}

/** Start from source: opening a file highlights it in the diagram. */
function FileList({
  graph,
  selected,
  pick,
}: {
  graph: Atlas;
  selected: string;
  pick: (node: Node) => void;
}) {
  const [filter, setFilter] = useState("");
  const files = React.useMemo(() => {
    const best = new Map<string, Node>();
    const order = ["program", "copybook", "jcl_job", "module"];
    for (const n of graph.nodes) {
      if (!n.path || !order.includes(n.kind)) continue;
      const old = best.get(n.path);
      if (!old || order.indexOf(n.kind) < order.indexOf(old.kind))
        best.set(n.path, n);
    }
    return [...best].sort(([a], [b]) => a.localeCompare(b));
  }, [graph]);
  const matches = files.filter(([path]) =>
    path.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <details>
      <summary>Source files ({files.length})</summary>
      <input
        type="search"
        aria-label="Filter source files"
        placeholder="Filter files"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      {matches.slice(0, 60).map(([path, n]) => (
        <button
          key={path}
          className="item explorer-row"
          title={path}
          aria-pressed={path === selected}
          onClick={() => pick(n)}
        >
          <span aria-hidden="true">▧</span>
          <span>{path}</span>
        </button>
      ))}
      {matches.length > 60 && (
        <small>{matches.length - 60} more. Filter to narrow.</small>
      )}
    </details>
  );
}

function App() {
  const compactHeader = React.useSyncExternalStore(
    observeHeader,
    () => compactQuery.matches,
  );
  const [pulse, setPulse] = useState(false);
  useEffect(() => {
    try {
      if (localStorage.getItem("codeatlas.ask-ai.seen")) return;
      localStorage.setItem("codeatlas.ask-ai.seen", "1");
    } catch {
      /* One pulse per mount when storage is unavailable. */
    }
    setPulse(true);
  }, []);
  const [collapsed, collapse] = useState(false);
  // A shared link opens straight on what it shows.
  const [initial] = useState(() => readLink());
  const pending = React.useRef(initial.at);
  const [welcome, setWelcome] = useState(() => !initial.repo && firstVisit());
  const [copied, setCopied] = useState(false);
  const [repos, setRepos] = useState<{ id: string; name: string }[]>([]),
    [repo, setRepo] = useState(""),
    [level, setLevel] = useState(0),
    [loadedGraph, setGraph] = useState<{ repo: string; data?: Atlas }>(),
    [loadedAtlas, setAtlas] = useState<{ repo: string; data?: Atlas }>(),
    [id, select] = useState(""),
    [error, fail] = useState(""),
    [query, search] = useState(""),
    [adding, add] = useState(false),
    [path, setPath] = useState(""),
    [busy, wait] = useState(false);
  // Never show one project's graph under another's name while switching.
  const graph = loadedGraph?.repo === repo ? loadedGraph.data : undefined;
  const atlas = loadedAtlas?.repo === repo ? loadedAtlas.data : undefined;
  function openProject(next: string) {
    // The old selection means nothing in another project.
    if (next !== repo) select("");
    setRepo(next);
  }
  const hasSelection = !!id;
  useEffect(() => {
    if (hasSelection && window.innerWidth < 1000) collapse(true);
  }, [hasSelection]);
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
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [mapToolbar, setMapToolbar] = useState<HTMLDivElement | null>(null);
  const [traffic, setTraffic] = useState<components["schemas"]["Traffic"]>();
  useEffect(() => setTraffic(undefined), [repo]);
  const [revision, refresh] = useState(0);
  const [view, setView] = useState(() =>
      modes.some((m) => m.views.includes(initial.view))
        ? initial.view
        : "Architecture",
    ),
    [line, setLine] = useState<number>(),
    [cursor, setCursor] = useState<number>();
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
          r.data?.find((x) => x.name === initial.repo)?.id ??
            r.data?.find((x) => x.name === "tutorial")?.id ??
            r.data?.[0]?.id ??
            "",
        );
      })
      .catch((e) => fail(String(e)));
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        if (!e.repeat) setCopilotOpen((open) => !open);
      }
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        input.current?.focus();
        input.current?.select();
        setSearchOpen(true);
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
          if (live) setGraph({ repo, data: r.data });
        })
        .catch((e) => live && fail(String(e)));
    return () => {
      live = false;
    };
  }, [repo, revision]);
  useEffect(() => {
    let live = true;

    if (repo)
      api
        .GET("/repos/{repo}/atlas", {
          params: { path: { repo }, query: { level } },
        })
        .then((r) => {
          if (live) setAtlas({ repo, data: r.data });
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
    setCursor(undefined);
    search("");
  }, [repo]);
  const node = graph?.nodes.find((n) => n.id === id);
  useEffect(() => {
    if (!graph || !pending.current) return;
    if (graph.nodes.some((n) => n.id === pending.current))
      select(pending.current);
    pending.current = "";
  }, [graph]);
  // Impact and Directions read the selection once, as they appear. When a link
  // opens them, that is before the linked selection has been applied.
  const startingId = graph?.nodes.some((n) => n.id === pending.current)
    ? pending.current
    : id;
  const projectName = repos.find((r) => r.id === repo)?.name;
  useHistory(
    graph && projectName && !pending.current
      ? { repo: projectName, view, at: node ? id : "" }
      : undefined,
    (to) => {
      const project = repos.find((r) => r.name === to.repo);
      if (!project) return;
      if (modes.some((m) => m.views.includes(to.view))) setView(to.view);
      if (project.id !== repo) {
        pending.current = to.at;
        openProject(project.id);
      } else {
        select(to.at);
        setLine(undefined);
      }
    },
  );
  const pick = (n: Node) => {
    select(n.id);
    setLine(undefined);
    setCursor(undefined);
  };
  const peek = useNodePeek(repo, view);
  const [codeRequest, requestCode] = useState(0);
  const [viewContext, setViewContext] = useState<{
    repo: string;
    summary: string;
    selection: string;
  }>();
  const [explainRequest, requestExplain] = useState<{
    question?: string;
    repo: string;
    id: string;
  }>();
  const [impactRequest, requestImpact] = useState<{
    repo: string;
    id: string;
  }>();
  async function nodeAction(action: PeekAction, n: Node) {
    if (action === "Export selection") {
      try {
        const response = await fetch("/api/export", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ repo, ids: [n.id], format: "json", level }),
        });
        if (!response.ok) throw Error("Selection export failed");
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "codeatlas-selection.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (error) {
        fail(String(error));
      }
      return;
    }
    pick(n);
    if (action === "Directions from here") setView("Directions");
    if (action === "Trace process") setView("Flow");
    if (action === "Show dependencies") setView("Dependencies");
    if (action === "What could break?") {
      requestImpact({ repo, id: n.id });
      setView("Impact");
    }
    if (action === "Open code") requestCode((v) => v + 1);
    if (action === "Explain") {
      requestExplain({ repo, id: n.id });
      setCopilotOpen(true);
    }
  }
  const childIds = new Set(
    id ? graph?.nodes.filter((n) => n.parent_id === id).map((n) => n.id) : [],
  );
  const term = query.trim();
  const [searchOpen, setSearchOpen] = useState(false);
  const [remote, setRemote] = useState<{
    repo: string;
    term: string;
    nodes: Node[];
  }>();
  useEffect(() => {
    if (!repo || !term || !searchOpen) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const { data } = await api.GET("/search", {
          params: { query: { repo, q: term } },
          signal: controller.signal,
        });
        if (data && !controller.signal.aborted)
          setRemote({ repo, term, nodes: data });
      } catch {
        /* Local graph results remain available. */
      }
    }, 100);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [term, repo, searchOpen]);
  const matches = React.useMemo(
    () =>
      !term
        ? []
        : remote?.repo === repo && remote.term === term
          ? remote.nodes
          : (graph?.nodes ?? [])
              .filter((n) =>
                (n.qualname + " " + n.path)
                  .toLowerCase()
                  .includes(term.toLowerCase()),
              )
              .slice(0, 100),
    [remote, repo, term, graph],
  );
  function ask() {
    if (!term || !repo) return;
    requestExplain({ repo, id, question: term });
    setCopilotOpen(true);
    setSearchOpen(false);
  }
  function openMatch(n: Node) {
    pick(n);
    setLevel(
      n.kind === "file"
        ? 2
        : n.kind === "domain"
          ? 0
          : n.kind === "package"
            ? 1
            : 3,
    );
    setSearchOpen(false);
  }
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
        const reply = await response.json().catch(() => undefined);
        if (!response.ok)
          throw Error(reply?.detail ?? `Upload failed (${response.status})`);
        job = reply;
      } else {
        const address = path.trim();
        const r = await api.POST("/repos", {
          body:
            import.meta.env.VITE_HOSTED || address.startsWith("https://")
              ? { url: address, path: "" }
              : { path: address, url: "" },
        });
        if (!r.data) {
          const { detail } = r.error as { detail?: unknown };
          throw Error(
            typeof detail === "string"
              ? detail
              : `The server refused the import (${r.response.status})`,
          );
        }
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
      openProject(job.repo);
      refresh((v) => v + 1);
      add(false);
      setPath("");
      if (job.note) fail(job.note);
      // Start a new project with the plain-language summary.
      setView("Insights");
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e));
    } finally {
      wait(false);
    }
  }
  const mode = modes.find((item) => item.views.includes(view)) ?? modes[0];
  const crumbs: Node[] = [];
  let parent = node;
  while (parent) {
    crumbs.unshift(parent);
    parent = graph?.nodes.find((n) => n.id === parent!.parent_id);
  }
  const headerActions = (
    <>
      <details className="tour-menu">
        <summary>Guided tour</summary>
        <div>
          {" "}
          <Tour
            key={"tour" + repo}
            repo={repo}
            onStep={(i) => {
              select(i);
              setView("Atlas");
              setLevel(3);
            }}
          />
        </div>
      </details>
      <button
        title="Copy a link to exactly this view"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(location.href);
            setCopied(true);
            setTimeout(() => setCopied(false), 1600);
          } catch {
            fail("Copy the address from the address bar instead.");
          }
        }}
      >
        {copied ? "Link copied" : "Copy link"}
      </button>
      <ExportMenu repo={repo} level={level} />
    </>
  );
  return (
    <>
      <header>
        <span className="wordmark">
          <b className="brand">⌖</b> CodeAtlas
        </span>
        <label className="repository-switcher">
          Repository
          <select
            aria-label="Repository"
            value={repo}
            onChange={(e) => openProject(e.target.value)}
          >
            {repos.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
        <div
          className="unified-search"
          onBlur={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget))
              setSearchOpen(false);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") setSearchOpen(false);
          }}
        >
          <input
            ref={input}
            aria-label="Search or ask"
            placeholder="Search or ask"
            title="Cmd/Ctrl+K to focus. Shift+Enter to ask Copilot."
            value={query}
            onFocus={() => setSearchOpen(true)}
            onChange={(e) => {
              search(e.target.value);
              setSearchOpen(true);
            }}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing || !term)
                return;
              e.preventDefault();
              if (
                e.shiftKey ||
                /\?$|^(who|what|when|where|why|how|which|can|could|does|do|is|are|explain|describe|summarize|show)\s/i.test(
                  term,
                )
              )
                ask();
              else if (matches[0]) openMatch(matches[0]);
            }}
          />
          {searchOpen && term && (
            <div className="search-results">
              {matches.slice(0, 12).map((n) => (
                <button key={n.id} onClick={() => openMatch(n)}>
                  <strong>{n.name}</strong>{" "}
                  <small>{n.path || n.qualname}</small>
                </button>
              ))}
              {!matches.length && <small>No symbol or file matches</small>}
              <button disabled={!repo} onClick={ask}>
                Ask Copilot · Shift+Enter
              </button>
            </div>
          )}
        </div>
        {compactHeader ? (
          <details className="header-overflow">
            <summary aria-label="More actions">…</summary>
            <div>{headerActions}</div>
          </details>
        ) : (
          headerActions
        )}
        <button data-guide="index" onClick={() => add(!adding)}>
          ＋ Index repository
        </button>
        <button
          onClick={() => document.body.classList.toggle("light")}
          aria-label="Toggle theme"
        >
          ◐
        </button>
        <button
          aria-label="Open welcome screen"
          title="Welcome and walkthroughs"
          onClick={() => setWelcome(true)}
        >
          ?
        </button>
      </header>
      {adding && (
        <form onSubmit={ingest} className="index-form">
          <p>
            <b>Map your own code.</b> Python, Java, COBOL, JCL or FORTRAN. Code
            is analyzed without running it. Hosted imports save source and
            diagrams in private storage linked to this browser.
          </p>
          <label>
            {import.meta.env.VITE_HOSTED
              ? "Public GitHub URL"
              : "Local folder or HTTPS Git URL"}{" "}
            <input
              autoFocus
              value={path}
              onChange={(e) => {
                setPath(e.target.value);
                // The address typed last wins over a file chosen earlier.
                if (upload.current) upload.current.value = "";
              }}
              placeholder={
                import.meta.env.VITE_HOSTED
                  ? "https://github.com/owner/repo"
                  : "https://github.com/owner/project or /path/to/project"
              }
            />
          </label>
          <label>
            or a ZIP file
            <input
              ref={upload}
              type="file"
              accept=".zip"
              aria-label="Upload ZIP repository"
            />
          </label>
          <button disabled={busy}>{busy ? "Indexing…" : "Index"}</button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="workspace-shell">
        <nav className="mode-rail" aria-label="Workspace modes">
          {modes.map((item) => (
            <button
              key={item.name}
              aria-label={item.name}
              aria-pressed={item === mode}
              onClick={() => {
                if (item !== mode) setView(item.views[0]);
              }}
            >
              <span aria-hidden="true">{item.icon}</span>
              <span className="rail-label" aria-hidden="true">
                {item.name}
              </span>
            </button>
          ))}
        </nav>
        <main
          data-mode={mode.name}
          className={[
            node && "has-inspector",
            collapsed && "explorer-collapsed",
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <aside>
            <button
              className="explorer-toggle"
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Expand Explorer" : "Collapse Explorer"}
              title={collapsed ? "Expand Explorer" : "Collapse Explorer"}
              onClick={() => collapse(!collapsed)}
            >
              {collapsed ? "☰" : "‹ Explorer"}
            </button>
            <div hidden={collapsed}>
              <details>
                <summary>Live</summary>
                <div id="atlas-live-room" />
                <button
                  disabled={!repo}
                  aria-pressed={!!traffic}
                  onClick={async () => {
                    if (traffic) {
                      setTraffic(undefined);
                      return;
                    }
                    const result = await api.GET("/repos/{repo}/traffic", {
                      params: { path: { repo } },
                    });
                    setTraffic(result.data);
                    setLevel(3);
                    setView("Atlas");
                  }}
                >
                  Runtime traffic
                </button>
                {traffic && (
                  <details open>
                    <summary>{traffic.observed.length} observed sites</summary>
                    {!traffic.observed.length && (
                      <p>
                        Run codeatlas trace in the repository to capture calls.
                      </p>
                    )}
                    {[
                      ["Dynamic", traffic.dynamic],
                      ["Unobserved", traffic.unobserved],
                    ].map(([label, ids]) => (
                      <details key={String(label)}>
                        <summary>
                          {label} · {ids.length}
                        </summary>
                        {[...traffic.observed, ...(graph?.edges ?? [])]
                          .filter((e) => ids.includes(e.id))
                          .map((e) => (
                            <button key={e.id} onClick={() => select(e.src)}>
                              {e.src.split("#").pop()} →{" "}
                              {e.dst.split("#").pop()}
                            </button>
                          ))}
                      </details>
                    ))}
                  </details>
                )}
                <button onClick={() => setWatch(!watch)} aria-pressed={watch}>
                  {watch ? "Stop watching" : "Watch files"}
                </button>
                {watch && <p>{liveStatus}</p>}
              </details>
              <details open>
                <summary>Lenses</summary>
                <label>
                  X-Ray lens
                  <select
                    data-guide="lens"
                    title={lensLabels[lens]?.[1]}
                    value={lens}
                    onChange={(e) => {
                      setLens(e.target.value);
                      // Lenses colour the Atlas map, so show it.
                      setView((v) =>
                        [
                          "Architecture",
                          "3D Map",
                          "Insights",
                          "Dependencies",
                        ].includes(v)
                          ? "Atlas"
                          : v,
                      );
                    }}
                  >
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
                      <option key={v} value={v} title={lensLabels[v]?.[1]}>
                        {lensLabels[v]?.[0] ?? v}
                      </option>
                    ))}
                  </select>
                </label>
              </details>
              {[
                "Domains",
                "Landmarks",
                ...(childIds.size ? ["Inside selection"] : []),
              ].map((section) => (
                <ExplorerRows
                  key={repo + section}
                  section={section}
                  selected={id}
                  pick={pick}
                  nodes={
                    graph?.nodes.filter((n) =>
                      section === "Domains"
                        ? n.kind === "domain"
                        : section === "Landmarks"
                          ? n.is_entry_point
                          : childIds.has(n.id),
                    ) ?? []
                  }
                />
              ))}
              {graph && (
                <FileList
                  key={repo}
                  graph={graph}
                  selected={node?.path ?? ""}
                  pick={pick}
                />
              )}
            </div>
          </aside>
          <section>
            <div className="view-head">
              <div className="title">
                <div>
                  <h1>{mode.name}</h1>
                  {mode.name === "Explore" && repo && (
                    <p>
                      {view === "Architecture"
                        ? "Application architecture"
                        : view === "3D Map"
                          ? "3D map"
                          : view === "Insights"
                            ? "Insights"
                            : view === "Atlas"
                              ? "Code map"
                              : "Dependencies"}{" "}
                      of {repos.find((r) => r.id === repo)?.name ?? repo},
                      generated from source
                    </p>
                  )}
                </div>
              </div>
              {mode.views.length > 1 && (
                <nav aria-label={mode.name + " views"}>
                  {mode.views.map((v) => (
                    <button
                      key={v}
                      aria-pressed={v === view}
                      onClick={() => setView(v)}
                    >
                      {v}
                    </button>
                  ))}
                </nav>
              )}
              {view === "Atlas" && (
                <div ref={setMapToolbar} className="map-toolbar" />
              )}
            </div>
            <div className="work-area">
              {view === "Atlas" && !id && graph && repo && (
                <Architecture repo={repo} graph={graph} fly={openMatch} />
              )}
              {view === "Architecture" && repo ? (
                <ArchitectureView
                  repo={repo}
                  name={repos.find((r) => r.id === repo)?.name ?? repo}
                  revision={revision}
                  graph={graph}
                  selected={id}
                  highlighted={lit}
                  onSelect={pick}
                  onTrace={(n) => {
                    pick(n);
                    setView("Flow");
                  }}
                />
              ) : view === "3D Map" && repo ? (
                <React.Suspense
                  fallback={<p className="loading">Loading the 3D map…</p>}
                >
                  <Map3D
                    repo={repo}
                    name={repos.find((r) => r.id === repo)?.name ?? repo}
                    revision={revision}
                    graph={graph}
                    selected={id}
                    highlighted={lit}
                    onSelect={pick}
                    onTrace={(n) => {
                      pick(n);
                      setView("Flow");
                    }}
                  />
                </React.Suspense>
              ) : view === "Insights" && graph ? (
                <InsightsView
                  repo={repo}
                  name={repos.find((r) => r.id === repo)?.name ?? repo}
                  revision={revision}
                  graph={graph}
                  go={setView}
                  pick={pick}
                  onTrace={(n) => {
                    pick(n);
                    setView("Flow");
                  }}
                  onImpact={(n) => {
                    pick(n);
                    requestImpact({ repo, id: n.id });
                    setView("Impact");
                  }}
                />
              ) : view === "Trust" ? (
                <Trust repo={repo} />
              ) : view === "Modernize" && graph ? (
                <Modernize
                  key={repo}
                  repo={repo}
                  graph={graph}
                  id={id}
                  pick={pick}
                />
              ) : view === "Compare" ? (
                <Compare key={repo} repo={repo} graph={graph} pick={pick} />
              ) : view === "Time" ? (
                <Time repo={repo} />
              ) : view === "Impact" && graph ? (
                <ImpactView
                  key={repo}
                  repo={repo}
                  name={repos.find((r) => r.id === repo)?.name ?? repo}
                  revision={revision}
                  graph={graph}
                  id={startingId}
                  autoImpact={
                    impactRequest?.repo === repo && impactRequest.id === id
                  }
                  consumeImpact={() => requestImpact(undefined)}
                  pick={select}
                  highlight={(ids) => {
                    highlight(ids);
                    setLevel(3);
                  }}
                />
              ) : view === "Directions" && graph ? (
                <Routing
                  key={repo}
                  graph={graph}
                  repo={repo}
                  id={startingId}
                  pick={select}
                  highlight={(ids) => {
                    highlight(ids);
                    setLevel(3);
                  }}
                />
              ) : view !== "Atlas" ? (
                <React.Suspense
                  fallback={<p className="loading">Loading the diagram…</p>}
                >
                  <Diagram
                    repo={repo}
                    id={id}
                    view={view}
                    onSelect={select}
                    peek={view === "Dependencies" ? peek : undefined}
                    onLine={setLine}
                    cursor={cursor ?? line}
                    graph={graph}
                  />
                </React.Suspense>
              ) : (
                <>
                  {atlas?.nodes.length ? (
                    <MapView
                      data={atlas}
                      onClear={() => select("")}
                      level={level}
                      onLevel={setLevel}
                      selected={id}
                      highlighted={lit}
                      values={values}
                      onSelect={pick}
                      repo={repo}
                      peek={peek}
                      toolbar={mapToolbar}
                      answerNodes={graph}
                      selectCitation={(key) => {
                        const n = graph?.nodes.find((n) => n.id === key);
                        if (n) openMatch(n);
                        else select(key);
                      }}
                      followUp={(summary) => {
                        setViewContext({ repo, summary, selection: id });
                        setCopilotOpen(true);
                        search("");
                        input.current?.focus();
                      }}
                      traffic={traffic?.observed}
                      follow={(l, key) => {
                        setLevel(l);
                        select(key);
                      }}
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
              {crumbs.length > 0 && (
                <footer className="crumbs">
                  {crumbs.map((n) => (
                    <button key={n.id} onClick={() => pick(n)}>
                      {n.name}
                    </button>
                  ))}
                </footer>
              )}
              {node?.path && (
                <React.Suspense fallback={null}>
                  <Source
                    repo={repo}
                    openRequest={codeRequest}
                    node={node}
                    line={line}
                    onCursor={setCursor}
                    graph={graph!}
                    onView={(v, n) => {
                      pick(n);
                      setView(v);
                    }}
                    onSave={() => refresh((v) => v + 1)}
                    onLocate={(n) => {
                      select(n.id);
                      setLevel(3);
                    }}
                  />
                </React.Suspense>
              )}
            </div>
          </section>
          {node && (
            <aside className="inspector" aria-label="Inspector">
              <div className="inspector-heading">
                <span>{node.kind}</span>
                <h2 title={node.name}>{node.name}</h2>
              </div>
              <details open>
                <summary>Risk</summary>
                <RiskBadge repo={repo} node={node} />
              </details>
              <details open>
                <summary>Metrics</summary>
                <code>{node.path || node.qualname}</code>
                <dl>
                  {Object.entries(node.metrics ?? {})
                    .filter(([k, v]) => k in metricLabels && v !== 0)
                    .map(([k, v]) => (
                      <React.Fragment key={k}>
                        <dt title={metricLabels[k][1]}>{metricLabels[k][0]}</dt>
                        <dd>{v}</dd>
                      </React.Fragment>
                    ))}
                </dl>
              </details>
              <details open>
                <summary>Connections</summary>
                {(["Used by", "Uses"] as const).map((direction) => {
                  const incoming = direction === "Used by";
                  const neighbors = new Set(
                    graph?.edges
                      .filter(
                        (e) =>
                          e.kind !== "CONTAINS" &&
                          (incoming ? e.dst : e.src) === node.id,
                      )
                      .map((e) => (incoming ? e.src : e.dst)),
                  );
                  return (
                    <details key={direction}>
                      <summary>
                        {direction} ({neighbors.size})
                      </summary>
                      {graph?.nodes
                        .filter((n) => neighbors.has(n.id))
                        .map((n) => (
                          <button
                            className="connection"
                            key={n.id}
                            title={n.qualname}
                            onClick={() => pick(n)}
                          >
                            {n.name}
                          </button>
                        ))}
                    </details>
                  );
                })}
              </details>
              <details open>
                <summary>Actions</summary>
                {(
                  [
                    "Open code",
                    "Trace process",
                    "Show dependencies",
                    "What could break?",
                    "Directions from here",
                  ] as const
                ).map((action) => (
                  <button key={action} onClick={() => nodeAction(action, node)}>
                    {action}
                  </button>
                ))}
              </details>
            </aside>
          )}
        </main>
      </div>
      <NodePeek
        peek={peek}
        repo={repo}
        node={graph?.nodes.find((n) => n.id === peek.target?.id)}
        findCitation={(key) => graph?.nodes.find((n) => n.id === key)}
        selectCitation={select}
        act={nodeAction}
      />
      <div
        id="copilot-panel"
        className="floating-copilot"
        role="region"
        aria-label="Copilot"
        hidden={!copilotOpen}
      >
        <Copilot
          key={repo}
          repo={repo}
          selection={id}
          pick={select}
          highlight={highlight}
          graph={graph}
          explainRequest={
            explainRequest?.repo === repo ? explainRequest : undefined
          }
          consumeExplain={() => requestExplain(undefined)}
          context={viewContext?.repo === repo ? viewContext : undefined}
          clearContext={() => setViewContext(undefined)}
          open={copilotOpen}
          onClose={() => setCopilotOpen(false)}
          playHop={(from, to) => {
            setView((v) =>
              v === "Architecture" || v === "3D Map" ? v : "Atlas",
            );
            setLevel(3);
            highlight([from, to]);
            select(to);
          }}
        />
      </div>
      {welcome && (
        <Welcome
          close={() => setWelcome(false)}
          addProject={() => {
            setWelcome(false);
            add(true);
          }}
          start={(guide) => {
            collapse(false);
            setCopilotOpen(guide === "ask");
            if (guide !== "ask")
              setView(guide === "explore" ? "Architecture" : "Impact");
          }}
        />
      )}
      <footer className="status">
        <button
          className={"copilot-launch" + (pulse ? " first-pulse" : "")}
          onAnimationEnd={() => setPulse(false)}
          aria-controls="copilot-panel"
          aria-expanded={copilotOpen}
          aria-keyshortcuts="Meta+J Control+J"
          onClick={() => setCopilotOpen((v) => !v)}
        >
          Ask AI
        </button>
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
