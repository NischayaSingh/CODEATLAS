import { Welcome } from "./components/Welcome";
import { Home } from "./components/Home";
import { RemoveProject } from "./components/RemoveProject";
import { HOME, readLink, useHistory } from "./lib/link";
import { nodeAt, type Place } from "./lib/place";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ExportMenu } from "./components/Extras";
import { Tour } from "./components/Tour";
import { About } from "./components/About";
import { useGist } from "./lib/gist";
import { Icon, shortcut, type IconName } from "./components/Icons";
import { askName, useModel } from "./lib/assistant";
import { askToSignIn, hosted, mustSignIn } from "./lib/account";
import { AccountMenu, AccountNotice, SignIn } from "./components/Account";
import { ImportDialog } from "./components/ImportDialog";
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
import type { Story } from "./city/CityStage";
const CityStage = React.lazy(() => import("./city/CityStage"));
import { api, type Atlas, type Node } from "./lib/client";
import { nearestCode } from "./lib/code";
import "./styles/style.css";
import "./styles/workspace.css";
import "./styles/polish.css";
import "./styles/theme.css";
import "./styles/shell.css";
import "./styles/space.css";
import "./styles/dock.css";

const Diagram = React.lazy(() => import("./views/diagram/Diagram"));
const Source = React.lazy(() => import("./components/Source"));
const Workbench = React.lazy(() => import("./views/impact/Workbench"));
const EDITING = "AI Impact";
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
const modes: { name: string; icon: IconName; views: string[] }[] = [
  {
    name: "Explore",
    icon: "explore",
    views: ["Architecture", "3D Map", "Insights", "Dependencies", "Atlas"],
  },
  { name: "Trace", icon: "trace", views: ["Flow", "Directions"] },
  { name: "Impact", icon: "impact", views: ["Impact"] },
  // On its own, or nobody finds it.
  { name: EDITING, icon: "spark", views: [EDITING] },
  { name: "History", icon: "history", views: ["Time", "Compare"] },
  { name: "Modernize", icon: "modernize", views: ["Modernize"] },
  { name: "Trust", icon: "trust", views: ["Trust"] },
];
// In 3D these share the window with the city. The others are drawings that need
// all of it.
const BESIDE = [
  "Architecture",
  "Insights",
  "Flow",
  "Dependencies",
  "Directions",
  "Impact",
  "Time",
  "Compare",
  "Modernize",
  "Trust",
];
const ABOUT_CLOSED = "codeatlas.about.closed";
/** The projects whose summary the user has closed. */
function closedAbout(): string[] {
  try {
    const found = JSON.parse(localStorage.getItem(ABOUT_CLOSED) ?? "[]");
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
}
function closeAbout(repo: string) {
  try {
    const kept = [...closedAbout().filter((r) => r !== repo), repo].slice(-50);
    localStorage.setItem(ABOUT_CLOSED, JSON.stringify(kept));
  } catch {
    /* Then it opens again next time. */
  }
}
/** Whether this browser can draw in 3D, and the user has not turned it off. */
function startsIn3D() {
  try {
    if (localStorage.getItem("codeatlas.3d") === "off") return false;
  } catch {
    /* Then it starts in 3D each time. */
  }
  return canDraw3D;
}
const canDraw3D = (() => {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
})();
const languages: Record<string, string> = {
  py: "Python",
  python: "Python",
  ts: "TypeScript / JavaScript",
  sol: "Solidity",
  java: "Java",
  cobol: "COBOL",
  cbl: "COBOL",
  jcl: "JCL",
  fortran: "FORTRAN",
  f: "FORTRAN",
};
const compactQuery = window.matchMedia("(width < 1100px)");
function observeHeader(notify: () => void) {
  compactQuery.addEventListener("change", notify);
  return () => compactQuery.removeEventListener("change", notify);
}
type Branch = {
  label: string;
  own?: Node;
  kids: Map<string, Branch>;
  count: number;
};
/** Domains named a.b.c become folders within folders, so hundreds stay readable. */
function domainTree(nodes: Node[]) {
  const named = new Map<string, number>();
  for (const n of nodes) named.set(n.name, (named.get(n.name) ?? 0) + 1);
  const root: Branch = { label: "", kids: new Map(), count: 0 };
  for (const n of nodes) {
    const parts = n.name.split(".");
    // One folder can hold code in several languages, each its own domain.
    if (named.get(n.name)! > 1)
      parts[parts.length - 1] += " · " + (languages[n.lang] ?? n.lang);
    let at = root;
    for (const part of parts) {
      at.count++;
      let next = at.kids.get(part);
      if (!next) {
        next = { label: part, kids: new Map(), count: 0 };
        at.kids.set(part, next);
      }
      at = next;
    }
    at.count++;
    at.own = n;
  }
  return root;
}
function ExplorerRow({
  node,
  label,
  selected,
  pick,
}: {
  node: Node;
  label?: string;
  selected: string;
  pick: (node: Node) => void;
}) {
  return (
    <button
      className="item explorer-row"
      onClick={() => pick(node)}
      aria-pressed={node.id === selected}
      title={node.qualname || node.name}
    >
      <span aria-hidden="true">
        <Icon
          size={14}
          name={
            node.kind === "domain"
              ? "folder"
              : node.is_entry_point
                ? "flag"
                : "code"
          }
        />
      </span>
      <span>{label ?? node.name}</span>
      {!!node.metrics?.fan_in && (
        <small title="Incoming references">{node.metrics.fan_in}</small>
      )}
    </button>
  );
}
function DomainBranch({
  branch,
  open,
  selected,
  pick,
}: {
  branch: Branch;
  open: boolean;
  selected: string;
  pick: (node: Node) => void;
}) {
  // A folder holding one thing only is shown as that thing.
  while (!branch.own && branch.kids.size === 1) {
    const [kid] = branch.kids.values();
    branch = { ...kid, label: branch.label + "." + kid.label };
  }
  const own = branch.own && (
    <ExplorerRow
      node={branch.own}
      label={branch.label}
      selected={selected}
      pick={pick}
    />
  );
  if (!branch.kids.size) return own ?? null;
  return (
    <details className="explorer-group" open={open}>
      <summary>
        <span>{branch.label}</span>
        <small>{branch.count}</small>
      </summary>
      {own}
      {[...branch.kids.values()]
        .sort((a, b) => a.label.localeCompare(b.label))
        .map((kid) => (
          <DomainBranch
            key={kid.label}
            branch={kid}
            open={false}
            selected={selected}
            pick={pick}
          />
        ))}
    </details>
  );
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
  // A long list of domains is shown as a tree, and can be filtered.
  const tree = section === "Domains" && nodes.length > 12;
  const filtered = (landmarks || tree) && filter.trim();
  const matches = filtered
    ? nodes.filter((n) =>
        (n.name + " " + n.path)
          .toLowerCase()
          .includes(filter.trim().toLowerCase()),
      )
    : nodes;
  const root = React.useMemo(
    () => (tree ? domainTree(nodes) : undefined),
    [tree, nodes],
  );
  // One folder can hold code in several languages: say which, when listed flat.
  const shared = React.useMemo(() => {
    const seen = new Set<string>(),
      twice = new Set<string>();
    if (section === "Domains")
      for (const n of nodes) (seen.has(n.name) ? twice : seen).add(n.name);
    return twice;
  }, [section, nodes]);
  const row = (n: Node) => (
    <ExplorerRow
      key={n.id}
      node={n}
      label={
        shared.has(n.name)
          ? n.name + " · " + (languages[n.lang] ?? n.lang)
          : undefined
      }
      selected={selected}
      pick={pick}
    />
  );
  const kind = section.toLowerCase();
  return (
    <details open>
      <summary>
        {section}
        {nodes.length > 0 && <small>{nodes.length}</small>}
      </summary>
      {(landmarks || tree) && (
        <input
          type="search"
          aria-label={"Filter " + kind}
          placeholder={"Filter " + kind}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      )}
      {root && !filtered
        ? [...root.kids.values()]
            .sort((a, b) => a.label.localeCompare(b.label))
            .map((kid) => (
              <DomainBranch
                key={kid.label}
                branch={kid}
                open={root.kids.size <= 4}
                selected={selected}
                pick={pick}
              />
            ))
        : matches.slice(0, landmarks ? 8 : 80).map(row)}
      {filtered && !matches.length && <small>Nothing matches.</small>}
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
          <span aria-hidden="true">
            <Icon name="file" size={14} />
          </span>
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
  // On a narrow window the Explorer opens over the work, so it starts closed.
  const [collapsed, collapse] = useState(
    () => startsIn3D() || window.innerWidth < 900,
  );
  const [light, setLight] = useState(() =>
    document.body.classList.contains("light"),
  );
  const [threeD, set3D] = useState(startsIn3D);
  React.useLayoutEffect(() => {
    document.body.classList.toggle("three-d", threeD);
  }, [threeD]);
  function toggle3D() {
    try {
      localStorage.setItem("codeatlas.3d", threeD ? "off" : "on");
    } catch {
      /* The choice then lasts until the page is closed. */
    }
    if (threeD) setView((v) => (v === "City" ? "Architecture" : v));
    else setView((v) => (v === "Architecture" ? "City" : v));
    set3D(!threeD);
  }
  // A panel beside the city can be given the whole window.
  const [wide, setWide] = useState(false);
  const [story, tell] = useState<Story>();
  function toggleTheme() {
    document.body.classList.toggle("light", !light);
    try {
      localStorage.setItem("codeatlas.theme", light ? "dark" : "light");
    } catch {
      /* The choice then lasts until the page is closed. */
    }
    setLight(!light);
  }
  // Whether the list of projects has arrived, so an empty one can say so.
  const [loaded, setLoaded] = useState(false);
  // A shared link opens straight on what it shows.
  const [initial] = useState(() => readLink());
  const pending = React.useRef(initial.at);
  const [welcome, setWelcome] = useState(false);
  // The front page comes first, unless a link leads into a project.
  const [home, setHome] = useState(!initial.repo);
  const [removing, askRemove] = useState<components["schemas"]["Repo"]>();
  const [copied, setCopied] = useState(false);
  const [repos, setRepos] = useState<components["schemas"]["Repo"][]>([]),
    [repo, setRepo] = useState(""),
    [level, setLevel] = useState(0),
    [loadedGraph, setGraph] = useState<{ repo: string; data?: Atlas }>(),
    [loadedAtlas, setAtlas] = useState<{ repo: string; data?: Atlas }>(),
    [id, select] = useState(""),
    [error, fail] = useState(""),
    [query, search] = useState(""),
    [adding, add] = useState(false);
  // On the hosted copy a project belongs to an account.
  const addProject = () => (mustSignIn() ? askToSignIn("project") : add(true));
  // Never show one project's graph under another's name while switching.
  const graph = loadedGraph?.repo === repo ? loadedGraph.data : undefined;
  const atlas = loadedAtlas?.repo === repo ? loadedAtlas.data : undefined;
  function openProject(next: string) {
    // The old selection means nothing in another project.
    if (next !== repo) select("");
    setRepo(next);
    setHome(!next);
  }
  // Without a project there is nothing else to show.
  const atHome = home || (loaded && !repo);
  const hasSelection = !!id;
  useEffect(() => {
    if (hasSelection && window.innerWidth < 1000) collapse(true);
  }, [hasSelection]);
  // Goes up when anything about the project may have changed.
  const [revision, refresh] = useState(0);
  // Goes up when its files were read from disk again.
  const [reads, setReads] = useState(0);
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
      setReads((v) => v + 1);
      refresh((v) => v + 1);
    };
    socket.onerror = () => setLiveStatus("Watch unavailable");
    return () => socket.close();
  }, [watch, repo]);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const asking = askName(useModel());
  const [mapToolbar, setMapToolbar] = useState<HTMLDivElement | null>(null);
  const [traffic, setTraffic] = useState<components["schemas"]["Traffic"]>();
  useEffect(() => setTraffic(undefined), [repo]);
  const [view, setView] = useState(() =>
      modes.some((m) => m.views.includes(initial.view))
        ? initial.view
        : startsIn3D() && (!initial.view || initial.view === "City")
          ? "City"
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
  const input = React.useRef<HTMLInputElement>(null);
  useEffect(() => {
    api
      .GET("/repos")
      .then((r) => {
        setRepos(r.data ?? []);
        if (!r.data)
          throw Error(`Your projects did not load (${r.response.status}).`);
        if (!initial.repo) return;
        const linked = r.data.find((x) => x.name === initial.repo);
        if (linked) setRepo(linked.id);
        else fail(`There is no project named ${initial.repo} here.`);
      })
      .catch((e) => fail(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoaded(true));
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
    // The map of this project stays up while it is read again, so open edits and
    // reports are not lost.
    let live = true;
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
    const linked = nodeAt(graph, pending.current);
    if (linked) select(linked.id);
    pending.current = "";
  }, [graph]);
  // Impact and Directions read the selection once, as they appear. When a link
  // opens them, that is before the linked selection has been applied.
  const startingId = nodeAt(graph, pending.current)?.id ?? id;
  const projectName = repos.find((r) => r.id === repo)?.name;
  useHistory(
    atHome
      ? HOME
      : graph && projectName && !pending.current
        ? { repo: projectName, view, at: node ? id : "" }
        : undefined,
    (to) => {
      if (!to.repo) {
        setHome(true);
        return;
      }
      const project = repos.find((r) => r.name === to.repo);
      if (!project) return;
      if (threeD && to.view === "City") setView("City");
      if (modes.some((m) => m.views.includes(to.view))) setView(to.view);
      if (project.id !== repo) {
        pending.current = to.at;
        openProject(project.id);
      } else {
        setHome(false);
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
  const [codeRequest, setCodeRequest] = useState({
    id: "",
    count: 0,
    note: "",
  });
  const requestCode = (id: string) =>
    setCodeRequest((v) => ({ id, count: v.count + 1, note: "" }));
  /** Opens the code of an item, or the nearest code when it has none itself. */
  function openCode(n: Node) {
    const found = graph && nearestCode(graph, n);
    if (!found) {
      fail("No code in this project belongs to " + n.name + ".");
      return;
    }
    pick(found.node);
    setLine(found.line);
    setCodeRequest((v) => ({
      id: found.node.id,
      count: v.count + 1,
      note: found.note,
    }));
  }
  const [editRequest, setEditRequest] = useState<{
    repo: string;
    path: string;
    line: number;
    count: number;
  }>();
  /** Opens a file in AI Impact, where an edit is tried before it is saved. */
  function editCode(path?: string | null, line = 1) {
    if (path)
      setEditRequest((r) => ({ repo, path, line, count: (r?.count ?? 0) + 1 }));
    setView(EDITING);
  }
  const [example, setExample] = useState<{
    repo: string;
    name: string;
    count: number;
  }>();
  /** Opens a project on one of its screens, such as from the front page. */
  function openOn(project: string, place: Place) {
    if (project === repo && graph) {
      setHome(false);
      const n = nodeAt(graph, place.at ?? "");
      if (n) pick(n);
      if (n && place.view === "Impact") requestImpact({ repo, id: n.id });
    } else {
      pending.current = place.at ?? "";
      openProject(project);
    }
    const name = place.example;
    if (name)
      setExample((x) => ({
        repo: project,
        name,
        count: (x?.count ?? 0) + 1,
      }));
    // Without 3D there is no city, and the summary says most.
    setView(place.view === "City" && !threeD ? "Insights" : place.view);
  }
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
    if (action === "Change report") {
      requestImpact({ repo, id: n.id });
      setView("Impact");
    }
    if (action === "Open code") openCode(n);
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
  // The result the arrow keys have reached.
  const [active, setActive] = useState(0);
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
  async function imported(job: components["schemas"]["Job"]) {
    const list = await api.GET("/repos");
    setRepos(list.data ?? []);
    openProject(job.repo);
    refresh((v) => v + 1);
    add(false);
    fail(job.note ?? "");
    // Start a new project with the plain-language summary.
    setView("Insights");
  }
  function removed(gone: string) {
    askRemove(undefined);
    setRepos(repos.filter((r) => r.id !== gone));
    if (gone === repo) openProject("");
  }
  // The guided tour ends with the project it is about.
  const [touring, setTouring] = useState(false);
  useEffect(() => setTouring(false), [repo]);
  // What the project is about has the side of the window until something is selected.
  // Closed once, it stays closed for that project.
  const gist = useGist(repo, revision);
  const [about, setAbout] = useState(false);
  useEffect(() => setAbout(!!repo && !closedAbout().includes(repo)), [repo]);
  useEffect(() => {
    if (hasSelection) setAbout(false);
  }, [hasSelection]);
  const pickId = (key: string) => {
    const n = graph?.nodes.find((n) => n.id === key);
    if (n) pick(n);
  };
  const [reading, setReading] = useState(false);
  /** Read the project again after its code changed outside this app. */
  async function readAgain() {
    setReading(true);
    try {
      let { data: job } = await api.POST("/repos/{repo}/refresh", {
        params: { path: { repo } },
      });
      while (job && job.state !== "done" && job.state !== "failed") {
        await new Promise((r) => setTimeout(r, 300));
        ({ data: job } = await api.GET("/jobs/{key}", {
          params: { path: { key: job.id } },
        }));
      }
      if (job?.state !== "done")
        throw Error(job?.message ?? "The project could not be read again.");
      fail(job.note ?? "");
      setReads((v) => v + 1);
      refresh((v) => v + 1);
    } catch (error) {
      fail(error instanceof Error ? error.message : String(error));
    } finally {
      setReading(false);
    }
  }
  const mode = modes.find((item) => item.views.includes(view)) ?? modes[0];
  const views =
    threeD && mode.name === "Explore" ? ["City", ...mode.views] : mode.views;
  const beside = threeD && !wide && BESIDE.includes(view);
  // On a narrow window it would cover the report, which says the same.
  const inspected =
    node &&
    !copilotOpen &&
    view !== EDITING &&
    !(view === "Impact" && compactHeader) &&
    !(touring && compactHeader) &&
    !beside;
  // Nothing is selected on a map, so its side is free.
  const idle =
    !node &&
    !copilotOpen &&
    !touring &&
    (view === "City" ? !!graph : view === "Atlas" && !!atlas?.nodes.length);
  const crumbs: Node[] = [];
  let parent = node;
  while (parent) {
    crumbs.unshift(parent);
    parent = graph?.nodes.find((n) => n.id === parent!.parent_id);
  }
  // The hosted version keeps a copy, so there are no files to go back to.
  const readButton = repo && !import.meta.env.VITE_HOSTED && (
    <button
      className={
        (compactHeader ? "header-action read-again" : "read-again") +
        (reading ? " busy" : "")
      }
      aria-label="Read the project again"
      title="Read the project again, after its code changed"
      disabled={reading}
      onClick={readAgain}
    >
      <Icon name="refresh" size={16} />
      {compactHeader && "Read the project again"}
    </button>
  );
  const project = repos.find((r) => r.id === repo);
  // On the hosted copy the samples are always there, and belong to nobody.
  const own = hosted ? repos.filter((r) => !r.sample) : repos;
  // Samples, and projects that others share, are not this visitor's to delete.
  const removeButton = project && (!hosted || project.role === "owner") && (
    <button
      className={compactHeader ? "header-action" : "icon-button"}
      aria-label={"Delete " + project.name}
      title="Delete this project from CodeAtlas"
      onClick={() => askRemove(project)}
    >
      <Icon name="trash" size={16} />
      {compactHeader && "Delete this project"}
    </button>
  );
  const headerActions = (
    <>
      {compactHeader && readButton}
      {compactHeader && removeButton}
      <button
        className="header-action"
        aria-pressed={touring}
        disabled={!graph}
        title="See the places worth knowing first, one after another"
        onClick={(e) => {
          e.currentTarget.closest("details")?.removeAttribute("open");
          setTouring(!touring);
        }}
      >
        <Icon name="tour" size={16} />
        Guided tour
      </button>
      <button
        className="header-action"
        title={
          "Copy a link to exactly this view. It opens " +
          (import.meta.env.VITE_HOSTED
            ? "for you, and for people you share the project with"
            : "on this computer only")
        }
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
        <Icon name={copied ? "check" : "link"} size={16} />
        {copied ? "Link copied" : "Copy link"}
      </button>
      <ExportMenu repo={repo} level={level} />
    </>
  );
  return (
    <>
      {threeD && (
        <React.Suspense fallback={null}>
          <CityStage
            graph={atHome ? undefined : graph}
            name={projectName ?? ""}
            selected={id}
            view={view}
            lens={lens}
            values={values}
            lit={lit}
            story={story}
            light={light}
            empty={atHome}
            covered={!atHome && view !== "City" && (!beside || compactHeader)}
            pick={pick}
            openAt={(n, line) => {
              pick(n);
              setLine(line);
              requestCode(n.id);
            }}
            clear={() => select("")}
          />
        </React.Suspense>
      )}
      <header data-covers="top" className={atHome ? "at-home" : undefined}>
        <button className="wordmark" title="Home" onClick={() => setHome(true)}>
          <b className="brand">
            <Icon name="mark" size={22} />
          </b>
          CodeAtlas
        </button>
        {!atHome && (
          <>
            <label className="repository-switcher" title="Repository">
              <Icon name="folder" size={16} />
              <select
                aria-label="Repository"
                value={repo}
                disabled={!repos.length}
                onChange={(e) => openProject(e.target.value)}
              >
                {repos.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </label>
            {!compactHeader && readButton}
            {!compactHeader && removeButton}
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
              <Icon name="search" size={16} />
              <input
                ref={input}
                aria-label="Search or ask"
                placeholder="Search the code, or ask a question"
                title="Shift+Enter asks the question instead of searching."
                value={query}
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => {
                  search(e.target.value);
                  setActive(0);
                  setSearchOpen(true);
                }}
                onKeyDown={(e) => {
                  const shown = Math.min(matches.length, 12);
                  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                    e.preventDefault();
                    if (shown)
                      setActive(
                        (i) =>
                          (i + (e.key === "ArrowDown" ? 1 : shown - 1)) % shown,
                      );
                    return;
                  }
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
                  else if (shown) openMatch(matches[active] ?? matches[0]);
                }}
              />
              <kbd>{shortcut("K")}</kbd>
              {searchOpen && term && (
                <div className="search-results">
                  {matches.slice(0, 12).map((n, i) => (
                    <button
                      key={n.id}
                      className={i === active ? "active" : undefined}
                      onMouseEnter={() => setActive(i)}
                      onClick={() => openMatch(n)}
                    >
                      <span className="kind">{n.kind.replace(/_/g, " ")}</span>
                      <strong>{n.name}</strong>{" "}
                      <small>{n.path || n.qualname}</small>
                    </button>
                  ))}
                  {!matches.length && <small>No symbol or file matches</small>}
                  <button className="search-ask" disabled={!repo} onClick={ask}>
                    <Icon name="spark" size={15} />
                    <span>
                      {asking} about “{term}”
                    </span>
                    <kbd>Shift ↵</kbd>
                  </button>
                </div>
              )}
            </div>
            {compactHeader ? (
              <details className="header-overflow">
                <summary aria-label="More actions">
                  <Icon name="more" />
                </summary>
                <div>{headerActions}</div>
              </details>
            ) : (
              headerActions
            )}
          </>
        )}
        <button data-guide="index" onClick={addProject}>
          <Icon name="plus" size={16} />
          <span>Add repository</span>
        </button>
        {canDraw3D && (
          <button
            className="switch-3d"
            aria-pressed={threeD}
            title={
              threeD ? "Go back to the flat view" : "Show the code as a city"
            }
            onClick={toggle3D}
          >
            <Icon name="cube" size={16} />
            3D
          </button>
        )}
        <button
          className="icon-button"
          onClick={toggleTheme}
          aria-label="Toggle theme"
          title={
            light ? "Switch to the dark theme" : "Switch to the light theme"
          }
        >
          <Icon name={light ? "moon" : "sun"} />
        </button>
        <button
          className="icon-button"
          aria-label="Open welcome screen"
          title="Welcome and walkthroughs"
          onClick={() => setWelcome(true)}
        >
          <Icon name="help" />
        </button>
        <AccountMenu />
      </header>
      {adding && <ImportDialog close={() => add(false)} done={imported} />}
      {removing && (
        <RemoveProject
          project={removing}
          close={() => askRemove(undefined)}
          removed={removed}
        />
      )}
      <SignIn />
      {!error && <AccountNotice />}
      {error && (
        <div className="toast" role="alert">
          <Icon name="alert" />
          <p>{error}</p>
          <button aria-label="Dismiss" onClick={() => fail("")}>
            <Icon name="close" size={16} />
          </button>
        </div>
      )}
      <div className="workspace-shell" {...(atHome && { inert: "" })}>
        <nav
          className="mode-rail"
          aria-label="Workspace modes"
          data-covers="rail"
        >
          {modes.map((item) => (
            <button
              key={item.name}
              aria-label={item.name}
              aria-pressed={item === mode}
              onClick={() => {
                if (item !== mode)
                  setView(
                    threeD && item.name === "Explore" ? "City" : item.views[0],
                  );
              }}
            >
              <Icon name={item.icon} size={20} />
              <span className="rail-label" aria-hidden="true">
                {item.name}
              </span>
            </button>
          ))}
        </nav>
        <main
          data-mode={mode.name}
          className={[
            node && view !== EDITING && !copilotOpen && "has-inspector",
            copilotOpen && "asking",
            collapsed && "explorer-collapsed",
            threeD &&
              (view === "City"
                ? "on-city"
                : beside
                  ? "beside-city"
                  : "over-city"),
          ]
            .filter(Boolean)
            .join(" ")}
        >
          <aside data-covers="explorer">
            <button
              className="explorer-toggle"
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Expand Explorer" : "Collapse Explorer"}
              title={collapsed ? "Expand Explorer" : "Collapse Explorer"}
              onClick={() => collapse(!collapsed)}
            >
              <Icon name="panel" size={16} />
              {!collapsed && <span>Explorer</span>}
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
                    <summary>
                      {traffic.observed.length} calls seen running
                    </summary>
                    {!traffic.observed.length && (
                      <p>
                        Run codeatlas trace in the repository to capture calls.
                        Every run adds to what is known.
                      </p>
                    )}
                    {!!traffic.sessions?.length && (
                      <details>
                        <summary>
                          Recorded runs · {traffic.sessions.length}
                        </summary>
                        {traffic.sessions.slice(0, 12).map((s) => (
                          <p key={s.at + s.command}>
                            {new Date(s.at).toLocaleString()}
                            <br />
                            <code>{s.command}</code>
                            <br />
                            {s.kept === s.calls
                              ? s.calls + " links"
                              : s.kept +
                                " of " +
                                s.calls +
                                " links still hold. The code of the others changed."}
                          </p>
                        ))}
                      </details>
                    )}
                    <p>
                      {traffic.unresolved} calls name something that the source
                      does not explain.
                    </p>
                    {[
                      ["Only seen running", traffic.dynamic],
                      ["Read, but not seen running", traffic.unobserved],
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
                          ? threeD
                            ? "City"
                            : "Atlas"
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
          <section data-covers={beside && repo ? "right" : undefined}>
            {!(atHome && !repo) && (
              <>
                <div
                  className="view-head"
                  data-covers={threeD && view === "City" ? "top" : undefined}
                >
                  <div className="title">
                    <div>
                      <h1>
                        {view === EDITING
                          ? EDITING
                          : view === "Impact"
                            ? "Change report"
                            : mode.name}
                      </h1>
                      {(view === "Impact" || view === EDITING) && (
                        <p>
                          {view === EDITING
                            ? "Edit the code, and see what the edit does before you save it"
                            : "What a change breaks, which rules and tests matter, and how risky it is"}
                        </p>
                      )}
                      {mode.name === "Explore" && repo && (
                        <p>
                          {view === "City"
                            ? "The code city"
                            : view === "Architecture"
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
                  {threeD && BESIDE.includes(view) && !compactHeader && (
                    <button
                      className="widen"
                      aria-pressed={wide}
                      title={
                        wide
                          ? "Show the city beside it"
                          : "Use the whole window"
                      }
                      aria-label="Use the whole window"
                      onClick={() => {
                        // The whole window: the explorer makes way too.
                        if (!wide) collapse(true);
                        setWide(!wide);
                      }}
                    >
                      <Icon name="widen" size={16} />
                    </button>
                  )}
                  {views.length > 1 && (
                    <nav aria-label={mode.name + " views"}>
                      {views.map((v) => (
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
                  {view === "City" ? null : view === "Architecture" && repo ? (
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
                      gist={gist}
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
                      tell={tell}
                    />
                  ) : view === "Compare" ? (
                    <Compare key={repo} repo={repo} graph={graph} pick={pick} />
                  ) : view === "Time" ? (
                    <Time repo={repo} />
                  ) : view === EDITING && graph ? (
                    <React.Suspense
                      fallback={<p className="loading">Loading the editor…</p>}
                    >
                      <Workbench
                        key={repo}
                        repo={repo}
                        name={projectName ?? repo}
                        graph={graph}
                        selected={
                          node?.path
                            ? { path: node.path, line: node.start_line ?? 1 }
                            : undefined
                        }
                        request={
                          editRequest?.repo === repo ? editRequest : undefined
                        }
                        highlight={highlight}
                        tell={tell}
                        saved={async () => {
                          const list = await api.GET("/repos");
                          if (list.data) setRepos(list.data);
                        }}
                        openProject={openProject}
                        start={example?.repo === repo ? example : undefined}
                      />
                    </React.Suspense>
                  ) : view === "Impact" && graph ? (
                    <ImpactView
                      onAsk={(key, question) => {
                        requestExplain({ repo, id: key, question });
                        setCopilotOpen(true);
                      }}
                      onStudy={() => setView("Trust")}
                      onEdit={(key) => {
                        const n = graph.nodes.find((n) => n.id === key);
                        editCode(n?.path, n?.start_line ?? 1);
                      }}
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
                      openCode={requestCode}
                      tell={tell}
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
                      tell={tell}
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
                            : "Add a repository to explore its source."}
                        </div>
                      )}
                    </>
                  )}
                  {crumbs.length > 0 && view !== EDITING && (
                    <footer className="crumbs">
                      {crumbs.map((n) => (
                        <button key={n.id} onClick={() => pick(n)}>
                          {n.name}
                        </button>
                      ))}
                    </footer>
                  )}
                  {node?.path && view !== EDITING && (
                    <React.Suspense fallback={null}>
                      <Source
                        onAnalyze={editCode}
                        repo={repo}
                        openRequest={codeRequest.count}
                        asked={codeRequest.id === id}
                        note={codeRequest.id === id ? codeRequest.note : ""}
                        startClosed={
                          (view === "Impact" || view === "City") &&
                          codeRequest.id !== id
                        }
                        reads={reads}
                        node={node}
                        covers={view === "City" ? "bottom" : undefined}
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
                  {touring && graph && (
                    <Tour
                      key={repo}
                      repo={repo}
                      name={projectName ?? ""}
                      gist={gist}
                      graph={graph}
                      visit={(stop) => {
                        select(stop);
                        setLine(undefined);
                        setView(threeD ? "City" : "Atlas");
                        setLevel(stop ? 3 : 0);
                      }}
                      close={() => setTouring(false)}
                    />
                  )}
                </div>
              </>
            )}
          </section>
          {inspected && (
            <aside
              className="inspector"
              aria-label="Inspector"
              data-covers={threeD ? "right" : undefined}
            >
              <div className="inspector-heading">
                <span>{node.kind.replace(/_/g, " ")}</span>
                <h2 title={node.name}>{node.name}</h2>
                <button
                  aria-label="Close inspector"
                  title="Clear the selection"
                  onClick={() => select("")}
                >
                  <Icon name="close" size={16} />
                </button>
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
                    "Change report",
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
          {idle && about && !compactHeader ? (
            <About
              name={projectName ?? ""}
              gist={gist}
              threeD={threeD}
              pick={pickId}
              tour={() => setTouring(true)}
              more={() => setView("Insights")}
              close={() => {
                setAbout(false);
                closeAbout(repo);
              }}
            />
          ) : idle && view === "City" ? (
            <button
              className="about-open"
              onClick={() =>
                compactHeader ? setView("Insights") : setAbout(true)
              }
            >
              <Icon name="help" size={16} />
              About this project
            </button>
          ) : idle ? (
            <aside className="inspector inspector-empty" aria-label="Inspector">
              <Icon name="explore" size={24} />
              <strong>Nothing selected</strong>
              <p>
                Select a region of the map to see its risk, what uses it and
                what it uses.
              </p>
              <button onClick={() => setAbout(true)}>About this project</button>
            </aside>
          ) : null}
        </main>
      </div>
      {atHome && (
        <Home
          repos={repos}
          loaded={loaded}
          city={threeD}
          open={(id, place) => (place ? openOn(id, place) : openProject(id))}
          add={addProject}
          added={async (job, place) => {
            await imported(job);
            openOn(job.repo, place);
          }}
          remove={askRemove}
        />
      )}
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
        aria-label={asking}
        hidden={!copilotOpen || atHome}
        data-covers={threeD && copilotOpen ? "right" : undefined}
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
              v === "Architecture" || v === "3D Map"
                ? v
                : threeD
                  ? "City"
                  : "Atlas",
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
            addProject();
          }}
          start={(guide) => {
            // The steps point at controls that need an open project.
            openProject(repo || (repos[0]?.id ?? ""));
            collapse(false);
            setCopilotOpen(guide === "ask");
            if (guide !== "ask")
              setView(
                guide !== "explore"
                  ? "Impact"
                  : threeD
                    ? "City"
                    : "Architecture",
              );
          }}
        />
      )}
      <footer className="status" data-covers="bottom">
        <span className="status-project">
          <i
            className={(atHome ? loaded : graph) ? "on" : undefined}
            aria-hidden="true"
          />
          {(atHome
            ? loaded &&
              own.length + (own.length === 1 ? " project" : " projects")
            : projectName) || "Connecting…"}
        </span>
        {!atHome && graph && (
          <>
            <span>{graph.nodes.length.toLocaleString()} symbols</span>
            <span>{graph.edges.length.toLocaleString()} relationships</span>
          </>
        )}
        <span className="status-note">
          {import.meta.env.VITE_HOSTED
            ? "Hosted workspace"
            : "Running on this computer"}
        </span>
        {!atHome && (
          <button
            className={"copilot-launch" + (pulse ? " first-pulse" : "")}
            onAnimationEnd={() => setPulse(false)}
            aria-controls="copilot-panel"
            aria-expanded={copilotOpen}
            aria-keyshortcuts="Meta+J Control+J"
            onClick={() => setCopilotOpen((v) => !v)}
          >
            <Icon name="spark" size={16} />
            {asking}
            <kbd>{shortcut("J")}</kbd>
          </button>
        )}
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
