// The code city behind every screen. The panels float over it, and it acts out
// what they say.
import React from "react";
import type { Atlas, Node } from "../lib/client";
import { Icon } from "../components/Icons";
import {
  QUIET,
  around,
  build,
  flow,
  impact,
  locate,
  route,
  survey,
  type City,
  type Lot,
  type Road,
  type Scene,
} from "./model";
import { ROLES, byLayer, byLens, byProof, roleKeys, type Paint } from "./paint";
import { CityScene, type Hit, type Insets } from "./scene";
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

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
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

/** Everyone in the story. Tests are often spread over the whole city. */
function actors({ roles }: Scene) {
  const all = [...roles];
  const main = all.filter(([, role]) => role !== "test");
  return (main.length ? main : all).map(([i]) => i);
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
    const side = el.dataset.covers as keyof Insets;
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
}) {
  const tone = light ? "light" : "dark";
  const host = React.useRef<HTMLDivElement>(null);
  const names = React.useRef<HTMLDivElement>(null);
  const tip = React.useRef<HTMLDivElement>(null);
  const scene = React.useRef<CityScene>();
  const [turning, setTurning] = React.useState(false);

  const city = React.useMemo(() => {
    if (graph) {
      const { lots, roads } = survey(graph);
      return lots.length ? locate(build(lots, roads), graph) : undefined;
    }
    return empty ? sampleCity() : undefined;
  }, [graph, empty]);

  const chosen = graph && city?.where.get(selected);
  const told = React.useMemo((): { scene: Scene; keys: string } => {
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
    if (chosen) return { scene: around(city, chosen.building), keys: "near" };
    if (lit.length > 1) return { scene: route(city, lit), keys: "route" };
    return { scene: QUIET, keys: "" };
  }, [city, graph, view, story, selected, chosen?.building, lit]);

  const paint = React.useMemo((): Paint | undefined => {
    if (!city) return undefined;
    if (graph && view === "Trust") return byProof(city, graph, tone);
    // "Domain" is where the lens starts; layers say more at first sight.
    if (graph && lens !== "domain")
      return byLens(city, graph, lens, values, tone) ?? byLayer(city, tone);
    return byLayer(city, tone);
  }, [city, graph, view, lens, values, tone]);

  // ---- The scene itself ----
  const latest = React.useRef({ city, graph, pick, chosen, told });
  latest.current = { city, graph, pick, chosen, told };
  React.useEffect(() => {
    const s = new CityScene(host.current!, still());
    scene.current = s;
    s.onPick = (hit, twice) => {
      const { city, graph, pick, chosen } = latest.current;
      if (!hit || !city || !graph) return;
      const b = city.buildings[hit.building];
      if (twice) s.frameOn([hit.building]);
      // First the file, then the floor under the pointer.
      const inside = chosen?.building === hit.building && b.floors[hit.floor];
      const node = graph.nodes.find(
        (n) => n.id === (inside ? inside.id : b.id),
      );
      if (node) pick(node);
    };
    s.onHover = (hit, x, y) => {
      const el = tip.current;
      if (!el) return;
      const { city, chosen } = latest.current;
      const b = hit && city?.buildings[hit.building];
      el.hidden = !b;
      if (!b) return;
      const floor = b.floors[hit.floor];
      const near = chosen?.building === hit.building;
      el.children[0].textContent = b.name;
      el.children[1].textContent = b.store
        ? "Data store"
        : b.path.split("/").slice(0, -1).join("/") || "top folder";
      el.children[2].textContent = b.store
        ? ""
        : `${b.floors.length} function${b.floors.length === 1 ? "" : "s"} · ${b.lines.toLocaleString()} lines` +
          (floor?.name && near
            ? `\nFloor ${hit.floor + 1}: ${floor.name}. Click to open it`
            : "");
      const right = x > innerWidth - 300;
      el.style.transform = `translate(${x + (right ? -18 : 18)}px, ${y + 16}px)${right ? " translateX(-100%)" : ""}`;
    };
    s.onStop = () => setTurning(false);
    s.onFrame = () => place(s, latest.current, names.current!);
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
    if (told.keys === "near" && chosen) s?.frameOn([chosen.building]);
    else if (told.scene.roles.size) s?.frameOn(actors(told.scene));
    else s?.home();
  }, [told]);
  React.useEffect(() => {
    scene.current?.turn(empty && "sway");
    setTurning(empty && !still());
  }, [empty, city]);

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
        const now = JSON.stringify(room);
        if (before !== now && !scene.current?.moved) follow();
        before = now;
      });
    };
    const follow = () => {
      const { told, chosen } = latest.current;
      if (told.keys === "near" && chosen)
        scene.current?.frameOn([chosen.building]);
      else if (told.scene.roles.size)
        scene.current?.frameOn(actors(told.scene));
      else scene.current?.home();
    };
    const sizes = new ResizeObserver(measure);
    const watch = () => {
      sizes.disconnect();
      for (const el of document.querySelectorAll("[data-covers]"))
        sizes.observe(el);
      measure();
    };
    const changes = new MutationObserver(watch);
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
  return (
    <div
      className={
        "stage" + (empty ? " is-sample" : "") + (covered ? " is-covered" : "")
      }
    >
      <div className="stage-canvas" ref={host} />
      <div className="stage-names" ref={names} aria-hidden="true" />
      <div className="stage-tip" ref={tip} hidden>
        <b />
        <small />
        <span />
      </div>
      {graph && city && (
        <div className="stage-key">
          <b>{keys ? "On the map" : paint?.title}</b>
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
            A building is a file, each floor a function. More lines make it
            wider.
          </p>
        </div>
      )}
      {graph && city && (
        <div className="stage-tools" role="toolbar" aria-label="City view">
          <button
            title="Whole city"
            aria-label="Whole city"
            onClick={() => scene.current?.home()}
          >
            <Icon name="explore" size={17} />
          </button>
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
        </div>
      )}
      {graph && !city && (
        <p className="stage-none">This project has no files to build from.</p>
      )}
    </div>
  );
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
) {
  if (!city) {
    host.replaceChildren();
    return;
  }
  const { roles } = told.scene;
  const weight = {
    changed: 5,
    route: 4,
    area: 1,
    hit: 3,
    in: 2,
    out: 2,
    test: 1,
  };
  const wanted: { i: number; rank: number; role: string }[] = [];
  if (chosen) wanted.push({ i: chosen.building, rank: 9, role: "chosen" });
  for (const [i, role] of roles)
    if (i !== chosen?.building)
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
  const taken: [number, number, number, number][] = [];
  const shown: HTMLElement[] = [];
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
    const text = floor ? floor + "()" : b.name;
    const w = text.length * 7 + 20,
      h = 22;
    const box: [number, number, number, number] = [
      at.x - w / 2,
      at.y - h - 6,
      at.x + w / 2,
      at.y - 2,
    ];
    if (
      box[0] < left ||
      box[2] > right ||
      box[1] < 60 ||
      at.y > innerHeight - 40 ||
      (at.y > low && Math.abs(at.x - middle) < 130)
    )
      continue;
    if (
      taken.some(
        (t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1],
      )
    )
      continue;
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
