// The code city behind every screen. The panels float over it, and it acts out
// what they say.
import React from "react";
import { createPortal } from "react-dom";
import type { Atlas, Edge, Node } from "../lib/client";
import { Icon } from "../components/Icons";
import { pauseMotion, useMotion } from "../lib/motion";
import {
  QUIET,
  around,
  aroundFolder,
  build,
  flow,
  impact,
  inside,
  locate,
  neighbours,
  route,
  survey,
  type City,
  type Group,
  type Lot,
  type Road,
  type Scene,
} from "./model";
import { ROLES, byLayer, byLens, byProof, roleKeys, type Paint } from "./paint";
import type { Link } from "./paths";
import { CityScene, MOST_LINES, type Hit, type Insets } from "./scene";
import sample from "./sample.json";
import "./city.css";

/** What a screen wants the city to show. */
export type Story =
  | {
      kind: "impact";
      changed: string[];
      affected: string[];
      tests: string[];
      trails: string[][];
    }
  | { kind: "route"; ids: string[] }
  | { kind: "area"; domain: string };

const LETTERS = ["api", "domain", "data", "util", "test", "store"];

/** CodeAtlas drawn by CodeAtlas: what a visitor sees before adding a project. */
function sampleCity(): City {
  const lots = sample.files.map(([path, layer, lines, floors, entries]) => ({
    key: path as string,
    path: path as string,
    id: path as string,
    layer: LETTERS[layer as number],
    lines: lines as number,
    floors: Array.from({ length: floors as number }, () => ({
      id: "",
      name: "",
    })),
    entries: entries as number,
  })) as Lot[];
  const roads = sample.links.map(([from, to, count]) => ({
    from,
    to,
    count,
    kind: "call",
  })) as Road[];
  return build(lots, roads);
}

/** Whom the camera should look at. Tests are often spread over the whole city. */
function actors(city: City, { roles, from }: Scene) {
  const all = [...roles];
  if (from) {
    // What was clicked, and the closest of those that people walk to.
    const own = [...from].map((i) => city.buildings[i]);
    if (!own.length) return [];
    const x = own.reduce((a, b) => a + b.x, 0) / own.length,
      z = own.reduce((a, b) => a + b.z, 0) / own.length;
    const far = (i: number) =>
      Math.hypot(city.buildings[i].x - x, city.buildings[i].z - z);
    const others = all.map(([i]) => i).filter((i) => !from.has(i));
    return [...from, ...others.sort((a, b) => far(a) - far(b)).slice(0, 9)];
  }
  const main = all.filter(([, role]) => role !== "test");
  return (main.length ? main : all).map(([i]) => i);
}

const many = (n: number, one: string) =>
  n.toLocaleString() + " " + one + (n === 1 ? "" : "s");

/** The files worth a visit on the front page, those with the most links first. */
function sights(city: City) {
  const links = city.buildings.map(() => 0);
  for (const r of city.roads) {
    links[r.from]++;
    links[r.to]++;
  }
  return links
    .map((n, i) => ({ n, i }))
    .filter(({ n, i }) => n > 2 && city.buildings[i].layer !== "test")
    .sort((a, b) => b.n - a.n)
    .slice(0, 9)
    .map(({ i }) => i);
}

const VERBS: Record<string, string> = {
  CALLS: "calls",
  CALLS_PROGRAM: "calls",
  RUNTIME_CALLS: "calls",
  PERFORMS: "performs",
  INSTANTIATES: "creates",
  INHERITS: "extends",
  IMPORTS: "imports",
  READS: "reads",
  WRITES: "writes",
  ROUTES_TO: "leads to",
  EXECUTES: "runs",
  REFERS_TO: "refers to",
  HTTP_CALLS: "requests",
  COPIES: "copies in",
  USES: "uses",
};
type Tie = { edge: Edge; from: Node; to: Node; verb: string };
/** The places in the code that a link between two buildings stands for. */
function ties(city: City, graph: Atlas, link: Link): Tie[] {
  const at = (id: string) => city.where.get(id)?.building;
  const found = graph.edges.filter(
    (e) =>
      e.kind !== "CONTAINS" &&
      e.kind !== "CO_CHANGES" &&
      at(e.src) === link.from &&
      at(e.dst) === link.to,
  );
  const wanted = new Set(found.flatMap((e) => [e.src, e.dst]));
  const nodes = new Map(
    graph.nodes.filter((n) => wanted.has(n.id)).map((n) => [n.id, n]),
  );
  // An import says less than the call that it was made for.
  const rank = (e: Edge) => (e.kind === "IMPORTS" ? 1 : 0);
  return found
    .sort(
      (a, b) =>
        rank(a) - rank(b) ||
        (a.evidence[0]?.line ?? 0) - (b.evidence[0]?.line ?? 0),
    )
    .map((edge) => ({
      edge,
      from: nodes.get(edge.src)!,
      to: nodes.get(edge.dst)!,
      verb: VERBS[edge.kind] ?? "uses",
    }));
}
/** Which of the calls behind a link a plane stands for. They take turns. */
const aboard = (all: Tie[], plane: number): Tie | undefined =>
  all[((plane % all.length) + all.length) % all.length];
const called = (n: Node) =>
  n.name + (["function", "method"].includes(n.kind) ? "()" : "");

const PEOPLE = "codeatlas.people";
const KEY = "codeatlas.key";
const wants = (what: string) => {
  try {
    return localStorage.getItem(what) !== "off";
  } catch {
    return true;
  }
};
function remember(what: string, on: boolean) {
  try {
    localStorage.setItem(what, on ? "on" : "off");
  } catch {
    /* The choice then lasts until the page is closed. */
  }
}

/** The part of the window that no panel covers. */
function freeRoom(): Insets {
  const wide = innerWidth,
    high = innerHeight;
  const room = { left: 0, right: 0, top: 0, bottom: 0 };
  for (const el of document.querySelectorAll<HTMLElement>("[data-covers]")) {
    if (!el.offsetWidth || !el.offsetHeight) continue;
    // Under the front page.
    if (el.closest("[inert]")) continue;
    // Offsets, not the box on screen, which moves while a panel swings in.
    let x = 0,
      y = 0;
    for (
      let at: HTMLElement | null = el;
      at;
      at = at.offsetParent as HTMLElement | null
    ) {
      x += at.offsetLeft;
      y += at.offsetTop;
    }
    // On a phone the rail lies at the bottom, and the explorer is a button.
    const said = el.dataset.covers!;
    if (said === "explorer" && wide <= 600) continue;
    const side = (
      said === "rail"
        ? wide <= 600
          ? "bottom"
          : "left"
        : said === "explorer"
          ? "left"
          : said
    ) as keyof Insets;
    const depth = {
      left: x + el.offsetWidth,
      right: wide - x,
      top: y + el.offsetHeight,
      bottom: high - y,
    }[side];
    room[side] = Math.max(room[side], depth);
  }
  // On a narrow window a panel covers everything: leave the city where it is.
  if (wide - room.left - room.right < 220) room.left = room.right = 0;
  if (high - room.top - room.bottom < 160) room.bottom = 0;
  return room;
}

export default function CityStage({
  graph,
  name,
  selected,
  view,
  lens,
  values,
  lit,
  story,
  light,
  empty,
  covered,
  pick,
  openAt,
  clear,
}: {
  graph?: Atlas;
  name: string;
  selected: string;
  view: string;
  lens: string;
  values: Record<string, string | number>;
  lit: string[];
  story?: Story;
  light: boolean;
  /** There is no project: show the sample. */
  empty: boolean;
  /** A panel fills the window, and only the edges of the city show. */
  covered: boolean;
  pick: (node: Node) => void;
  /** Opens the code of an item at a line of its file. */
  openAt: (node: Node, line: number) => void;
  /** Lets go of the selected item. */
  clear: () => void;
}) {
  const tone = light ? "light" : "dark";
  const host = React.useRef<HTMLDivElement>(null);
  const names = React.useRef<HTMLDivElement>(null);
  const counts = React.useRef<HTMLDivElement>(null);
  const tip = React.useRef<HTMLDivElement>(null);
  const scene = React.useRef<CityScene>();
  const [turning, setTurning] = React.useState(false);
  const [people, setPeople] = React.useState(() => wants(PEOPLE));
  const [explained, explain] = React.useState(() => wants(KEY));
  const { paused, less } = useMotion();
  // Whether the city of the front page turns to and fro by itself.
  const sways = empty && !paused && !less;
  // The window that the front page leaves open on the city.
  const [hero, setHero] = React.useState<HTMLElement | null>(null);
  // A district that was clicked. It has no symbol of its own to select.
  const [folder, setFolder] = React.useState("");
  // The path that was clicked.
  const [link, setLink] = React.useState<Link & { plane?: number }>();
  // The group of links that was opened by its sign.
  const [group, setGroup] = React.useState<string>();
  // On the front page: the building that people are leaving.
  const [visit, setVisit] = React.useState(-1);
  const [touring, setTouring] = React.useState(true);
  const stops = React.useRef(0);

  const city = React.useMemo(() => {
    if (graph) {
      const { lots, roads } = survey(graph);
      return lots.length ? locate(build(lots, roads), graph) : undefined;
    }
    return empty ? sampleCity() : undefined;
  }, [graph, empty]);

  // Another project, another view or another choice: the folder is let go.
  React.useEffect(() => setFolder(""), [city, view]);
  React.useEffect(() => {
    setVisit(-1);
    setTouring(true);
    stops.current = 0;
  }, [city]);
  React.useEffect(() => {
    if (selected) setFolder("");
  }, [selected]);
  React.useEffect(() => {
    if (!folder && !link && !group) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (link) setLink(undefined);
      else if (group) setGroup(undefined);
      else setFolder("");
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [folder, link, group]);
  // A slow tour of the busiest files, until the visitor chooses one.
  React.useEffect(() => {
    if (!empty || !city || !touring) return;
    const all = sights(city);
    if (!all.length) return;
    const next = () => setVisit(all[stops.current++ % all.length]);
    // Paused, the first one says what there is to see.
    if (paused) return stops.current ? undefined : next();
    // The buildings rise first, where they do.
    const first = setTimeout(next, less && !stops.current ? 0 : 2600);
    const timer = setInterval(next, 11000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [empty, city, touring, paused, less]);

  const chosen = graph && city?.where.get(selected);
  const told = React.useMemo((): { scene: Scene; keys: string } => {
    if (city && !graph && visit >= 0)
      return { scene: around(city, visit), keys: "visit" };
    if (!city || !graph) return { scene: QUIET, keys: "" };
    if (view === "Impact" && story?.kind === "impact")
      return { scene: impact(city, story), keys: "impact" };
    if (view === "Directions" && story?.kind === "route")
      return { scene: route(city, story.ids), keys: "route" };
    if (view === "Modernize" && story?.kind === "area") {
      const roles: Scene["roles"] = new Map();
      for (const n of graph.nodes)
        if (n.domain_id === story.domain && n.layer !== "test") {
          const at = city.where.get(n.id);
          if (at) roles.set(at.building, "area");
        }
      return { scene: { roles, arcs: [] }, keys: "area" };
    }
    if (view === "Flow" && selected)
      return { scene: flow(city, graph, selected), keys: "route" };
    if (view === "Trust" || view === "Time" || view === "Compare")
      return { scene: QUIET, keys: "" };
    if (folder) return { scene: aroundFolder(city, folder), keys: "folder" };
    if (chosen) return { scene: around(city, chosen.building), keys: "near" };
    if (lit.length > 1) return { scene: route(city, lit), keys: "route" };
    return { scene: QUIET, keys: "" };
  }, [
    city,
    graph,
    view,
    story,
    selected,
    chosen?.building,
    lit,
    folder,
    visit,
  ]);

  const paint = React.useMemo((): Paint | undefined => {
    if (!city) return undefined;
    if (graph && view === "Trust") return byProof(city, graph, tone);
    // "Domain" is where the lens starts; layers say more at first sight.
    if (graph && lens !== "domain")
      return byLens(city, graph, lens, values, tone) ?? byLayer(city, tone);
    return byLayer(city, tone);
  }, [city, graph, view, lens, values, tone]);

  // ---- The scene itself ----
  /** Opens the file of a building, or one of its functions. */
  const enter = (i: number, id = city?.buildings[i].id) => {
    const node = graph?.nodes.find((n) => n.id === id);
    if (node) pick(node);
  };
  const latest = React.useRef({
    city,
    graph,
    enter,
    clear,
    chosen,
    told,
    folder,
    group,
  });
  latest.current = { city, graph, enter, clear, chosen, told, folder, group };
  React.useEffect(() => {
    const s = new CityScene(host.current!, paused, less);
    scene.current = s;
    s.onPick = (hit, twice, under) => {
      const { city, graph, enter, clear, chosen } = latest.current;
      if (!city) return;
      if (!graph) {
        // The front page: people leave from wherever the visitor points, and a
        // link leads on to its other end.
        const { link } = under;
        const next = hit?.building ?? under.group?.members[0];
        if (next === undefined && !link) return;
        setTouring(false);
        setVisit((now) =>
          link ? (now === link.to ? link.from : link.to) : next!,
        );
        return;
      }
      if (under.group) {
        // One line stands for a folder: draw its files, or go back.
        const { key } = under.group;
        setGroup((now) => (now === key ? undefined : key));
        return;
      }
      if (under.link) {
        // To the other end: over the roofs, or along with those who walk there.
        setLink({ ...under.link, plane: under.plane });
        s.beside = CARD;
        s.travel(under.link, under.overhead, under.plane);
        return;
      }
      if (hit) {
        const b = city.buildings[hit.building];
        if (twice) s.frameOn([hit.building]);
        // First the file, then the floor under the pointer.
        const same = chosen?.building === hit.building;
        enter(hit.building, (same && b.floors[hit.floor]?.id) || b.id);
        return;
      }
      const district = city.districts[under.district ?? -1];
      if (district) clear();
      setFolder(district?.path ?? "");
    };
    let known: { key: string; ties: Tie[] } = { key: "", ties: [] };
    s.onHover = (hit, x, y, under) => {
      const el = tip.current;
      if (!el) return;
      const { city, graph, chosen, folder, group } = latest.current;
      const say = (title: string, where: string, more: string) => {
        [title, where, more].forEach(
          (text, i) => (el.children[i].textContent = text),
        );
        const right = x > innerWidth - 300;
        el.style.transform = `translate(${x + (right ? -18 : 18)}px, ${y + 16}px)${right ? " translateX(-100%)" : ""}`;
        el.hidden = false;
      };
      el.hidden = true;
      if (!city) return;
      if (under.group) {
        const { name, members, count, role } = under.group;
        const files = members
          .slice(0, 4)
          .map((i) => city.buildings[i]?.label ?? "");
        if (members.length > 4) files.push(`and ${members.length - 4} more`);
        say(
          `${name}: ${many(members.length, members.some((i) => city.buildings[i]?.store) ? "store" : "file")}, ${many(count, "link")}`,
          (role === "in" ? "They use it:\n" : "It uses them:\n") +
            files.join("\n"),
          !graph
            ? "Click to go there"
            : group
              ? "Click to go back"
              : "Click to see its files",
        );
        return;
      }
      if (under.link) {
        const { from, to } = under.link;
        if (!city.buildings[from] || !city.buildings[to]) return;
        const key = from + ">" + to;
        if (graph && known.key !== key)
          known = { key, ties: ties(city, graph, under.link) };
        const found = graph ? known.ties : [];
        // A plane is one of the calls.
        const one =
          under.plane === undefined ? undefined : aboard(found, under.plane);
        if (one) {
          const line = one.edge.evidence[0]?.line;
          say(
            `${called(one.from)} ${one.verb} ${called(one.to)}`,
            `${city.buildings[from].label} → ${city.buildings[to].label}` +
              (line ? `, line ${line}` : ""),
            "Click to ride along",
          );
          return;
        }
        say(
          `${city.buildings[from].label} → ${city.buildings[to].label}`,
          found
            .slice(0, 3)
            .map((t) => `${called(t.from)} ${t.verb} ${called(t.to)}`)
            .concat(found.length > 3 ? `and ${found.length - 3} more` : [])
            .join("\n") || "One uses the other",
          !graph
            ? "Click to go to the other end"
            : under.overhead
              ? "Click to fly along"
              : "Click to go along this path",
        );
        return;
      }
      const b = hit && city.buildings[hit.building];
      if (b) {
        const floor = b.floors[hit.floor];
        const near = chosen?.building === hit.building;
        say(
          b.name,
          b.store
            ? "Data store"
            : b.path.split("/").slice(0, -1).join("/") || "top folder",
          b.store
            ? ""
            : `${many(b.floors.length, "function")} · ${many(b.lines, "line")}` +
                (floor?.name && near
                  ? `\nFloor ${hit.floor + 1}: ${floor.name}. Click to open it`
                  : ""),
        );
        return;
      }
      const district = city.districts[under.district ?? -1];
      if (district && graph && district.path !== folder)
        say(
          district.name,
          "Folder · " + many(district.files, "file"),
          "Click to see who comes and goes",
        );
    };
    s.onStop = () => setTurning(false);
    const signs: Parameters<typeof sign>[3] = new Map();
    const numbers: Parameters<typeof number>[3] = new Map();
    s.onFrame = () => {
      // Nothing is written under a panel.
      const panels = host.current!.parentElement!.querySelectorAll(
        ".stage-key, .stage-link, .stage-folder, .stage-tools",
      );
      const taken = [...panels].map((el): Box => {
        const { left, top, right, bottom } = el.getBoundingClientRect();
        return [left, top, right, bottom];
      });
      // Signs come first: they say what the names under them have in common.
      const now = { ...latest.current, open: setGroup };
      sign(s, now, counts.current!, signs, taken);
      place(s, now, names.current!, taken);
      number(s, now, counts.current!, numbers, taken);
    };
    // The scene is not part of React, so tests and screenshots can ask for it.
    (host.current as unknown as { city: CityScene }).city = s;
    return () => {
      s.dispose();
      scene.current = undefined;
    };
  }, []);
  React.useEffect(() => {
    if (city) scene.current?.show(city, empty ? "" : name, tone);
  }, [city]);
  React.useEffect(() => {
    if (paint) scene.current?.dress(paint.colours, told.scene, chosen, tone);
  }, [city, paint, told, chosen?.building, chosen?.floor, tone]);
  React.useEffect(() => {
    if (!city) return;
    // Go to where the story is, and back when it is over.
    const s = scene.current;
    // The front page keeps its view, with the words beside it.
    if (empty) return;
    if (told.scene.roles.size) s?.frameOn(actors(city, told.scene));
    else s?.home();
  }, [told]);
  React.useEffect(() => {
    setLink(undefined);
    setGroup(undefined);
  }, [told]);
  React.useEffect(() => {
    if (scene.current) scene.current.beside = link ? CARD : 0;
  }, [link]);
  React.useEffect(() => {
    const s = scene.current;
    if (s?.unfold(group) && !group && city && told.scene.roles.size)
      s.frameOn(actors(city, told.scene));
  }, [group]);
  React.useEffect(() => {
    scene.current?.hold(link);
  }, [link]);
  React.useEffect(() => {
    scene.current?.enclose(folder);
  }, [folder, city]);
  React.useEffect(() => {
    if (scene.current) scene.current.outdoors = !covered;
  }, [covered]);
  React.useEffect(() => {
    if (scene.current) scene.current.peopled = people;
  }, [people]);
  // The front page lies over the city, and passes on what happens beside its words.
  React.useEffect(() => {
    const hero = empty && document.querySelector<HTMLElement>(".home-hero");
    const s = scene.current;
    setHero(hero || null);
    if (!hero || !s) return;
    const beside = (e: MouseEvent) => e.target === hero;
    // Where the pointer took hold of the city.
    let grip: { x: number; y: number } | undefined;
    let dragged = false;
    const down = (e: PointerEvent) => {
      dragged = false;
      if (!beside(e) || e.button || !e.isPrimary) return;
      grip = { x: e.clientX, y: e.clientY };
    };
    const move = (e: PointerEvent) => {
      // It was let go outside of the page.
      if (!e.buttons) grip = undefined;
      if (grip && e.isPrimary) {
        const x = e.clientX - grip.x,
          y = e.clientY - grip.y;
        // A hand that is not quite steady still clicks.
        if (!dragged && Math.hypot(x, y) < 5) return;
        if (!dragged) {
          dragged = true;
          hero.setPointerCapture(e.pointerId);
          s.pointAt(undefined);
          hero.style.cursor = "grabbing";
        }
        s.drag(x, y);
        grip = { x: e.clientX, y: e.clientY };
        return;
      }
      s.pointAt(beside(e) ? { x: e.clientX, y: e.clientY } : undefined);
      hero.style.cursor = beside(e) ? s.cursor || "grab" : "";
    };
    const drop = () => {
      grip = undefined;
      hero.style.cursor = "";
    };
    const leave = () => s.pointAt(undefined);
    const click = (e: MouseEvent) => {
      // The end of a drag is not a click.
      if (beside(e) && !dragged) s.pickAt(e.clientX, e.clientY);
    };
    const until = new AbortController();
    const { signal } = until;
    hero.addEventListener("pointerdown", down, { signal });
    hero.addEventListener("pointermove", move, { signal });
    hero.addEventListener("pointerup", drop, { signal });
    hero.addEventListener("pointercancel", drop, { signal });
    hero.addEventListener("pointerleave", leave, { signal });
    hero.addEventListener("click", click, { signal });
    return () => {
      until.abort();
      s.pointAt(undefined);
    };
  }, [empty, city]);
  React.useEffect(() => {
    scene.current?.motion(paused, less);
  }, [paused, less]);
  React.useEffect(() => {
    scene.current?.turn(sways && "sway");
    setTurning(sways);
  }, [sways, city, paused]);

  // Panels open, close and change size: keep the city in what is left free.
  React.useEffect(() => {
    let timer = 0;
    let before = "";
    const measure = () => {
      cancelAnimationFrame(timer);
      timer = requestAnimationFrame(() => {
        const room = freeRoom();
        scene.current?.setInsets(room);
        const s = document.body.style;
        s.setProperty("--free-left", room.left + "px");
        s.setProperty("--free-right", room.right + "px");
        s.setProperty("--free-bottom", room.bottom + "px");
        // The key and the buttons do not both fit in a narrow strip of the city.
        document.body.toggleAttribute(
          "data-tight",
          innerWidth - room.left - room.right < 300,
        );
        const now = JSON.stringify(room);
        if (before !== now && !scene.current?.moved) follow();
        before = now;
      });
    };
    const follow = () => {
      const { told, city, graph } = latest.current;
      if (city && graph && told.scene.roles.size)
        scene.current?.frameOn(actors(city, told.scene));
      else scene.current?.home();
    };
    const sizes = new ResizeObserver(measure);
    const watch = () => {
      sizes.disconnect();
      for (const el of document.querySelectorAll("[data-covers]"))
        sizes.observe(el);
      measure();
    };
    // Names and numbers move with every picture, and cover nothing.
    const own = [names.current, counts.current, tip.current];
    const changes = new MutationObserver((all) => {
      if (all.some((c) => !own.some((el) => el?.contains(c.target)))) watch();
    });
    changes.observe(document.getElementById("root")!, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-covers", "hidden"],
    });
    addEventListener("resize", measure);
    watch();
    return () => {
      cancelAnimationFrame(timer);
      sizes.disconnect();
      changes.disconnect();
      removeEventListener("resize", measure);
    };
  }, []);

  const keys = told.keys ? roleKeys[told.keys] : undefined;
  const district =
    folder && city ? city.districts.find((d) => d.path === folder) : undefined;
  const whole = (
    <button
      title="Whole city"
      aria-label="Whole city"
      onClick={() => {
        scene.current?.home();
        if (!empty) return;
        scene.current?.turn(sways && "sway");
        setTurning(sways);
      }}
    >
      <Icon name="explore" size={17} />
    </button>
  );
  const moves = (
    <>
      <button
        title={turning ? "Stop turning" : "Turn slowly"}
        aria-label="Turn slowly"
        aria-pressed={turning}
        onClick={() => {
          scene.current?.turn(turning ? false : "round");
          setTurning(!turning);
        }}
      >
        <Icon name="refresh" size={16} />
      </button>
      <button
        title={paused ? "Let the city move" : "Pause everything that moves"}
        aria-label={paused ? "Play" : "Pause"}
        onClick={() => pauseMotion(!paused)}
      >
        <Icon name={paused ? "play" : "pause"} size={16} />
      </button>
    </>
  );
  return (
    <div
      className={
        "stage" + (empty ? " is-sample" : "") + (covered ? " is-covered" : "")
      }
    >
      <div className="stage-canvas" ref={host} />
      <div className="stage-names" ref={names} aria-hidden="true" />
      <div
        className="stage-counts"
        ref={counts}
        role="group"
        aria-label="Links"
      />
      <div className="stage-tip" ref={tip} hidden>
        <b />
        <small />
        <span />
      </div>
      {graph && city && (
        <div className={"stage-key" + (explained ? "" : " is-folded")}>
          <button
            aria-expanded={explained}
            title={explained ? "Fold this away" : "What the colours mean"}
            onClick={() => {
              explain(!explained);
              remember(KEY, !explained);
            }}
          >
            {keys ? "On the map" : paint?.title}
            <Icon name="chevron" size={14} />
          </button>
          <ul className={!keys && paint?.scale ? "scale" : undefined}>
            {keys
              ? keys.map(([role, label]) => (
                  <li key={role}>
                    <i style={{ background: ROLES[role][tone] }} />
                    {label}
                  </li>
                ))
              : paint?.keys.map((k) => (
                  <li key={k.label}>
                    <i style={{ background: k.colour }} />
                    {k.label}
                  </li>
                ))}
          </ul>
          {!keys && paint?.scale && (
            <span
              className="ramp"
              style={{
                background: `linear-gradient(90deg, ${paint.keys[0].colour}, ${paint.keys[1].colour})`,
              }}
            />
          )}
          <p>
            {told.keys === "near" || told.keys === "folder"
              ? "One line stands for a folder, the plane on it flies to the code that is used. Click a line or its sign to see the files, then a plane to ride along."
              : "A building is a file, each floor a function. Point at one to see its links, click it to follow them, or catch a plane."}
          </p>
        </div>
      )}
      {graph && city && (
        <div className="stage-tools" role="toolbar" aria-label="City view">
          {whole}
          <button
            title="From above"
            aria-label="From above"
            onClick={() => scene.current?.above()}
          >
            <Icon name="modernize" size={17} />
          </button>
          <button
            title="Zoom in"
            aria-label="Zoom in"
            onClick={() => scene.current?.zoom(0.7)}
          >
            +
          </button>
          <button
            title="Zoom out"
            aria-label="Zoom out"
            onClick={() => scene.current?.zoom(1.4)}
          >
            −
          </button>
          <button
            title={people ? "Empty the streets" : "Let people out"}
            aria-label="People in the streets"
            aria-pressed={people}
            onClick={() => {
              setPeople(!people);
              remember(PEOPLE, !people);
            }}
          >
            <Icon name="people" size={17} />
          </button>
          {moves}
        </div>
      )}
      {/* The page lies over the city, so there its buttons stand on the page. */}
      {empty &&
        city &&
        hero &&
        createPortal(
          <div className="stage-tools" role="toolbar" aria-label="City view">
            {whole}
            {moves}
          </div>,
          hero,
        )}
      {graph && city && district && (
        <FolderCard
          key={folder}
          city={city}
          folder={district.path}
          name={district.name}
          tone={tone}
          enter={enter}
          hint={(i) => scene.current?.hint(i)}
          close={() => setFolder("")}
        />
      )}
      {graph && city && link && (
        <LinkCard
          key={link.from + ">" + link.to + ">" + link.plane}
          city={city}
          graph={graph}
          link={link}
          enter={enter}
          openAt={openAt}
          travel={(overhead) => scene.current?.travel(link, overhead)}
          close={() => setLink(undefined)}
        />
      )}
      {graph && !city && (
        <p className="stage-none">This project has no files to build from.</p>
      )}
    </div>
  );
}

/** What a folder is linked with, beside the people who show it. */
function FolderCard({
  city,
  folder,
  name,
  tone,
  enter,
  hint,
  close,
}: {
  city: City;
  folder: string;
  name: string;
  tone: "light" | "dark";
  enter: (building: number) => void;
  /** Lights the paths of a building, or of none. */
  hint: (building: number) => void;
  close: () => void;
}) {
  const near = React.useMemo(() => neighbours(city, folder), [city, folder]);
  const biggest = React.useMemo(
    () =>
      inside(city, folder)
        .sort((a, b) => city.buildings[b].lines - city.buildings[a].lines)
        .slice(0, 5)
        .map((i) => ({ i, count: city.buildings[i].lines })),
    [city, folder],
  );
  const list = (
    title: string,
    role: string,
    items: { i: number; count: number }[],
    unit: string,
    none: string,
  ) => (
    <section
      data-role={role}
      style={
        role === "files"
          ? undefined
          : ({
              "--stage-role": ROLES[role as "in" | "out"][tone],
            } as React.CSSProperties)
      }
    >
      <h3>
        {title} {role !== "files" && <small>{items.length}</small>}
      </h3>
      {items.length ? (
        <ul>
          {items.slice(0, 7).map(({ i, count }) => (
            <li key={i}>
              <button
                title={city.buildings[i].path || city.buildings[i].name}
                onClick={() => enter(i)}
                onPointerEnter={() => hint(i)}
                onPointerLeave={() => hint(-1)}
                onFocus={() => hint(i)}
                onBlur={() => hint(-1)}
              >
                <span>{city.buildings[i].label}</span>
                <small>{many(count, unit)}</small>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p>{none}</p>
      )}
      {role !== "files" && items.length > 7 && (
        <p>and {items.length - 7} more</p>
      )}
    </section>
  );
  return (
    <aside className="stage-folder" data-covers="right" aria-label="Folder">
      <div className="stage-card-head">
        <Icon name="folder" size={18} />
        <h2 title={folder}>{name}</h2>
        <button aria-label="Close" title="Close (Esc)" onClick={close}>
          <Icon name="close" size={16} />
        </button>
        <p>{many(near.files, "file")}</p>
      </div>
      {list(
        "Used by",
        "in",
        near.in,
        "link",
        "Nothing outside this folder uses it.",
      )}
      {list(
        "Uses",
        "out",
        near.out,
        "link",
        "It uses nothing outside this folder.",
      )}
      {list("Biggest files", "files", biggest, "line", "")}
    </aside>
  );
}

/** What one path stands for: the calls behind it, each with its line of code. */
function LinkCard({
  city,
  graph,
  link,
  enter,
  openAt,
  travel,
  close,
}: {
  city: City;
  graph: Atlas;
  link: Link & { plane?: number };
  enter: (building: number) => void;
  openAt: (node: Node, line: number) => void;
  travel: (overhead: boolean) => void;
  close: () => void;
}) {
  const all = React.useMemo(() => ties(city, graph, link), [city, graph, link]);
  const [from, to] = [city.buildings[link.from], city.buildings[link.to]];
  // The call that the plane carries comes first.
  const carried =
    link.plane === undefined ? undefined : aboard(all, link.plane);
  const list = carried ? [carried, ...all.filter((t) => t !== carried)] : all;
  return (
    <aside className="stage-link" aria-label="Link">
      <div className="stage-card-head">
        <Icon name="trace" size={18} />
        <h2>
          <button title={from.path} onClick={() => enter(link.from)}>
            {from.label}
          </button>
          <span aria-label="uses">→</span>
          <button title={to.path || to.name} onClick={() => enter(link.to)}>
            {to.label}
          </button>
        </h2>
        <button aria-label="Close" title="Close (Esc)" onClick={close}>
          <Icon name="close" size={16} />
        </button>
        <p>
          {many(
            all.reduce((n, { edge }) => n + (edge.weight ?? 1), 0),
            "link",
          )}{" "}
          in the code
        </p>
      </div>
      <ul>
        {list.slice(0, 40).map(({ edge, from, to, verb }) => {
          const seen = edge.evidence[0];
          return (
            <li
              key={edge.id}
              data-carried={edge === carried?.edge || undefined}
            >
              <button
                title={seen?.snippet}
                onClick={() => openAt(from, seen?.line ?? from.start_line ?? 1)}
              >
                <span>
                  <b>{called(from)}</b> {verb} <b>{called(to)}</b>
                </span>
                {seen && (
                  <small>
                    line {seen.line}
                    {(edge.weight ?? 1) > 1 && ` ×${edge.weight}`}
                  </small>
                )}
              </button>
            </li>
          );
        })}
      </ul>
      {all.length > 40 && <p>and {all.length - 40} more</p>}
      <div className="stage-ways">
        <button onClick={() => travel(true)}>
          <Icon name="plane" size={15} /> Fly along it
        </button>
        <button onClick={() => travel(false)}>
          <Icon name="people" size={15} /> Walk along it
        </button>
      </div>
    </aside>
  );
}

/** Left, top, right and bottom of something on the page. */
type Box = [number, number, number, number];
const clash = (a: Box, b: Box) =>
  a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];

/** The part of the page where a mark can be seen. */
function clearRoom(): Box {
  const css = getComputedStyle(document.body);
  const side = (name: string) => parseFloat(css.getPropertyValue(name)) || 0;
  return [
    side("--free-left") + 6,
    64,
    innerWidth - side("--free-right") - 6,
    innerHeight - Math.max(40, side("--free-bottom") + 6),
  ];
}
/** Places a mark on the page, in the first of these spots of its link that is free. */
function settle(
  el: HTMLElement,
  at: (t: number) => { x: number; y: number } | undefined,
  spots: number[],
  w: number,
  taken: Box[],
  room: Box,
) {
  let done = false;
  // It stays where it was, if it can.
  const last = el.dataset.at;
  for (const t of last ? [Number(last), ...spots] : spots) {
    const p = at(t);
    if (!p) continue;
    const box: Box = [p.x - w / 2, p.y - 12, p.x + w / 2, p.y + 12];
    if (box[0] < room[0] || box[1] < room[1]) continue;
    if (box[2] > room[2] || box[3] > room[3]) continue;
    if (taken.some((b) => clash(b, box))) continue;
    taken.push(box);
    el.dataset.at = String(t);
    el.style.transform = `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px) translate(-50%, -50%)`;
    done = true;
    break;
  }
  if (el.hidden === done) el.hidden = !done;
  return done;
}

/** Signs in the air, where links that lead to the same folder fly together. */
function sign(
  scene: CityScene,
  { graph, open }: { graph?: Atlas; open: (key?: string) => void },
  host: HTMLElement,
  made: Map<string, { el: HTMLButtonElement; group: Group }>,
  taken: Box[],
) {
  const room = clearRoom();
  const signs = graph ? scene.signs() : [];
  const left = new Set(made.keys());
  for (const s of signs.sort((a, b) => b.group.count - a.group.count)) {
    const { group } = s;
    left.delete(group.key);
    let one = made.get(group.key);
    if (!one) {
      const el = document.createElement("button");
      const own = (one = { el, group });
      el.className = "stage-sign";
      el.append(document.createElement("span"), document.createElement("b"));
      el.onclick = () =>
        open(el.ariaPressed === "true" ? undefined : own.group.key);
      el.onpointerenter = (e) =>
        scene.touchSign(own.group, e.clientX, e.clientY);
      el.onfocus = () => {
        const { x, y } = el.getBoundingClientRect();
        if (el.matches(":focus-visible")) scene.touchSign(own.group, x, y);
      };
      el.onpointerleave = el.onblur = () => scene.touchSign(undefined);
      made.set(group.key, one);
      host.append(el);
    }
    one.group = group;
    const { el } = one;
    const files =
      s.open && group.links.length > MOST_LINES
        ? `${MOST_LINES} of ${group.links.length}`
        : String(group.members.length);
    if (el.children[0].textContent !== group.name)
      el.children[0].textContent = group.name;
    if (el.children[1].textContent !== files)
      el.children[1].textContent = files;
    if (el.ariaPressed !== String(s.open)) el.ariaPressed = String(s.open);
    el.style.setProperty("--stage-role", s.colour);
    const w = group.name.length * 7.2 + files.length * 7 + 40;
    settle(el, s.at, [0.6, 0.52, 0.44, 0.68, 0.36, 0.28], w, taken, room);
  }
  for (const key of left) {
    made.get(key)!.el.remove();
    made.delete(key);
  }
}

/** The width of the card of a link, with the gap before it. */
const CARD = 360;
/** Where on a link its number can be: at the top, or else a little beside it. */
const SPOTS = [0.5, 0.42, 0.58, 0.34, 0.66];
/** On top of each link overhead, how many places in the code it stands for. These
 *  are buttons, so that a thin line is easy to hit, also with the keyboard. */
function number(
  scene: CityScene,
  { graph }: { graph?: Atlas },
  host: HTMLElement,
  made: Map<string, { el: HTMLButtonElement; link: Link }>,
  taken: Box[],
) {
  const room = clearRoom();
  const links = graph ? scene.links() : [];
  const left = new Set(made.keys());
  links.sort((a, b) => +b.lit - +a.lit || b.count - a.count);
  let shown = 0;
  for (const { link, from, to, count, colour, lit, at } of links) {
    const key = from.key + ">" + to.key;
    left.delete(key);
    let one = made.get(key);
    if (!one) {
      const el = document.createElement("button");
      const own = (one = { el, link });
      el.onclick = () =>
        scene.onPick(undefined, false, { link: own.link, overhead: true });
      el.onpointerenter = (e) => scene.touch(own.link, e.clientX, e.clientY);
      el.onfocus = () => {
        const { x, y } = el.getBoundingClientRect();
        if (el.matches(":focus-visible")) scene.touch(own.link, x, y);
      };
      el.onpointerleave = el.onblur = () => scene.touch(undefined);
      made.set(key, one);
      host.append(el);
    }
    // Another project can have the same files in other places.
    one.link = link;
    const { el } = one;
    if (el.textContent !== String(count)) {
      el.textContent = String(count);
      el.setAttribute(
        "aria-label",
        `${from.label} uses ${to.label}: ${many(count, "link")}`,
      );
    }
    el.style.setProperty("--stage-role", colour);
    el.classList.toggle("is-lit", lit);
    const w = String(count).length * 7 + 16;
    if (shown < 18 && settle(el, at, SPOTS, w, taken, room)) shown++;
    else if (!el.hidden) el.hidden = true;
  }
  for (const key of left) {
    made.get(key)!.el.remove();
    made.delete(key);
  }
}

/** Names over the roofs that matter, left out where they would overlap. */
function place(
  scene: CityScene,
  {
    city,
    chosen,
    told,
  }: { city?: City; chosen?: Hit; told: { scene: Scene; keys: string } },
  host: HTMLElement,
  taken: Box[],
) {
  if (!city) {
    host.replaceChildren();
    return;
  }
  const { roles } = told.scene;
  const weight = {
    changed: 5,
    own: 5,
    route: 4,
    area: 1,
    // The files of a chosen folder: their neighbours need the names more.
    home: 0.5,
    hit: 3,
    in: 2,
    out: 2,
    test: 1,
  };
  const wanted: { i: number; rank: number; role: string }[] = [];
  if (chosen) wanted.push({ i: chosen.building, rank: 9, role: "chosen" });
  for (const [i, role] of roles)
    if (i !== chosen?.building && scene.named(i))
      // Of two alike, the bigger file is the better landmark.
      wanted.push({
        i,
        rank:
          weight[role] + Math.min(0.9, city.buildings[i].floors.length / 100),
        role,
      });
  if (!roles.size) {
    // At rest, the busiest files are the landmarks.
    const degree = city.buildings.map((b) => (b.store ? 3 : b.floors.length));
    for (const r of city.roads) {
      degree[r.from] += 1;
      degree[r.to] += 1;
    }
    degree
      .map((d, i) => ({ d, i }))
      .filter(({ i }) => city.buildings[i].layer !== "test")
      .sort((a, b) => b.d - a.d)
      .slice(0, 16)
      .forEach(({ i }, n) => wanted.push({ i, rank: 1 - n / 100, role: "" }));
  }
  wanted.sort((a, b) => b.rank - a.rank);
  const shown: HTMLElement[] = [];
  host.toggleAttribute("data-own", told.keys === "near");
  const css = getComputedStyle(document.body);
  const left = parseFloat(css.getPropertyValue("--free-left")) || 0,
    right =
      innerWidth - (parseFloat(css.getPropertyValue("--free-right")) || 0);
  // The button that opens the code sits here.
  const low = innerHeight - 80,
    middle = (left + right) / 2;
  for (const { i, role } of wanted.slice(0, 60)) {
    if (shown.length >= 18) break;
    const at = scene.roof(i, role === "chosen" ? 7.6 : 1);
    if (!at) continue;
    const b = city.buildings[i];
    const floor =
      role === "chosen" && chosen!.floor >= 0 && !b.store
        ? b.floors[chosen!.floor]?.name
        : "";
    const text = floor ? floor + "()" : b.label;
    const w = text.length * 7 + 20,
      h = 22;
    const box: Box = [at.x - w / 2, at.y - h - 6, at.x + w / 2, at.y - 2];
    if (
      box[0] < left ||
      box[2] > right ||
      box[1] < 60 ||
      at.y > innerHeight - 40 ||
      (at.y > low && Math.abs(at.x - middle) < 130)
    )
      continue;
    if (taken.some((t) => clash(t, box))) continue;
    taken.push(box);
    const el =
      (host.children[shown.length] as HTMLElement) ??
      host.appendChild(document.createElement("span"));
    if (el.textContent !== text) el.textContent = text;
    if (el.dataset.role !== role) el.dataset.role = role;
    el.style.transform = `translate(${Math.round(at.x)}px, ${Math.round(at.y - 6)}px) translate(-50%, -100%)`;
    shown.push(el);
  }
  while (host.children.length > shown.length) host.lastChild!.remove();
}
