// Pure data and geometry for the code city: folders become districts, files become
// buildings and functions become floors. No DOM and no WebGL here.
import * as d3 from "d3-hierarchy";
import type { Atlas, Node } from "../lib/client";

export type Floor = { id: string; name: string };
/** What one file is, before it has a place. */
export type Lot = {
  key: string;
  path: string;
  /** The symbol that stands for the whole file. */
  id: string;
  layer: string;
  lines: number;
  floors: Floor[];
  /** How many ways in from outside there are: routes, jobs, commands. */
  entries: number;
  store?: boolean;
};
export type Road = {
  from: number;
  to: number;
  count: number;
  kind: "call" | "data" | "route";
};
export type Building = Lot & {
  name: string;
  /** The name with as much of its folder as it takes to tell it from others. */
  label: string;
  x: number;
  z: number;
  /** The height of the ground it stands on. */
  y: number;
  w: number;
  d: number;
  h: number;
  /** The land around it, up to the streets. */
  plot: Plot;
};
export type Plot = { x: number; z: number; w: number; d: number };
/** A stretch of road between two plots, or along the edge of a district. */
export type Street = {
  x0: number;
  z0: number;
  x1: number;
  z1: number;
  wide: number;
};
export type District = {
  path: string;
  name: string;
  depth: number;
  x: number;
  z: number;
  y: number;
  w: number;
  d: number;
  files: number;
};
export type City = {
  buildings: Building[];
  districts: District[];
  roads: Road[];
  streets: Street[];
  /** From the id of any symbol to its building and floor. */
  where: Map<string, { building: number; floor: number }>;
  width: number;
  depth: number;
  tallest: number;
};

const WIDTH = 132,
  DEPTH = 92,
  STEP = 0.55;
export const FLOORS = new Set([
  "function",
  "method",
  "paragraph",
  "jcl_step",
  "program",
]);
const STORES = new Set(["table", "datafile", "common_block"]);
const STANDS_FOR = ["program", "copybook", "jcl_job", "module", "file"];
const SILOS = 24;

/** The files of a project and the links between them. */
// The architecture diagram's name for a layer, and the one used here.
const TIERS: Record<string, string> = {
  entry: "entry",
  interface: "api",
  service: "domain",
  data: "data",
  shared: "util",
};

export function survey(graph: Atlas): { lots: Lot[]; roads: Road[] } {
  const byPath = new Map<string, Node[]>();
  for (const n of graph.nodes)
    if (n.path && !n.is_external && !STORES.has(n.kind))
      byPath.set(n.path, [...(byPath.get(n.path) ?? []), n]);
  const lots: Lot[] = [];
  const unit = new Map<string, number>();
  for (const [path, nodes] of [...byPath].sort(([a], [b]) =>
    a < b ? -1 : 1,
  )) {
    const rank = (n: Node) => {
      const i = STANDS_FOR.indexOf(n.kind);
      return i < 0 ? 99 : i;
    };
    const whole = nodes.reduce((a, b) => (rank(b) < rank(a) ? b : a));
    const floors = nodes
      .filter((n) => FLOORS.has(n.kind) && n !== whole)
      .sort((a, b) => (a.start_line ?? 0) - (b.start_line ?? 0));
    const layers = new Map<string, number>();
    for (const n of floors.length ? floors : nodes)
      layers.set(n.layer, (layers.get(n.layer) ?? 0) + 1);
    const most = [...layers].reduce((a, b) => (b[1] > a[1] ? b : a))[0];
    for (const n of nodes) unit.set(n.id, lots.length);
    lots.push({
      key: path,
      path,
      id: whole.id,
      // Tests stand apart. The rest has the layer it has in the architecture diagram.
      layer:
        most === "test" ? most : (TIERS[graph.tiers?.[path] ?? ""] ?? most),
      lines: Math.max(
        1,
        whole.metrics?.sloc ?? 0,
        ...nodes.map((n) => n.end_line ?? 0),
      ),
      floors: floors.map((n) => ({ id: n.id, name: n.name })),
      entries: nodes.filter((n) => n.is_entry_point && n.layer !== "test")
        .length,
    });
  }
  // Only the stores that code on the map uses, the busiest first.
  const uses = new Map<string, number>();
  const stores = new Map(
    graph.nodes.filter((n) => STORES.has(n.kind)).map((n) => [n.id, n]),
  );
  for (const e of graph.edges)
    if (stores.has(e.dst) && unit.has(e.src))
      uses.set(e.dst, (uses.get(e.dst) ?? 0) + 1);
  for (const [id] of [...uses].sort((a, b) => b[1] - a[1]).slice(0, SILOS)) {
    unit.set(id, lots.length);
    lots.push({
      key: id,
      path: "",
      id,
      layer: "store",
      lines: uses.get(id)!,
      floors: [{ id, name: stores.get(id)!.name }],
      entries: 0,
      store: true,
    });
  }
  const roads = new Map<string, Road>();
  for (const e of graph.edges) {
    if (e.kind === "CONTAINS" || e.kind === "CO_CHANGES") continue;
    const from = unit.get(e.src),
      to = unit.get(e.dst);
    if (from === undefined || to === undefined || from === to) continue;
    const key = from + ">" + to;
    const road = roads.get(key);
    if (road) road.count += e.weight ?? 1;
    else
      roads.set(key, {
        from,
        to,
        count: e.weight ?? 1,
        kind: lots[to].store
          ? "data"
          : ["ROUTES_TO", "EXECUTES", "HTTP_CALLS"].includes(e.kind)
            ? "route"
            : "call",
      });
  }
  return { lots, roads: [...roads.values()] };
}

type Folder = { name: string; path: string; kids: Folder[]; lot?: number };

/** Folders within folders. One that only holds another is shown as one. */
function folders(lots: Lot[]): Folder {
  const root: Folder = { name: "", path: "", kids: [] };
  const known = new Map([["", root]]);
  lots.forEach((lot, i) => {
    if (lot.store) return;
    const parts = lot.path.split("/");
    let at = root;
    parts.slice(0, -1).forEach((name, depth) => {
      const path = parts.slice(0, depth + 1).join("/");
      let next = known.get(path);
      if (!next) {
        next = { name, path, kids: [] };
        known.set(path, next);
        at.kids.push(next);
      }
      at = next;
    });
    at.kids.push({
      name: parts[parts.length - 1],
      path: lot.path,
      kids: [],
      lot: i,
    });
  });
  const tidy = (f: Folder): Folder => {
    while (f.kids.length === 1 && f.kids[0].lot === undefined) {
      const only = f.kids[0];
      f = { ...only, name: (f.name ? f.name + "/" : "") + only.name };
    }
    return {
      ...f,
      kids: f.kids.map((k) => (k.lot === undefined ? tidy(k) : k)),
    };
  };
  return tidy(root);
}

type Box = { x0: number; y0: number; x1: number; y1: number };

/** The streets of a district: one along its edge, and one wherever two of its
 *  plots lie side by side. */
function between(
  whole: Box,
  parts: Box[],
  wide: number,
  margin: number,
): Street[] {
  const near = wide / 2,
    edge = Math.min(margin * 0.62, Math.max(wide, margin * 0.5));
  const x0 = Math.min(...parts.map((p) => p.x0)) - edge / 2,
    x1 = Math.max(...parts.map((p) => p.x1)) + edge / 2,
    z0 = Math.min(...parts.map((p) => p.y0)) - edge / 2,
    z1 = Math.max(...parts.map((p) => p.y1)) + edge / 2;
  const found: Street[] = [
    { x0, z0, x1, z1: z0, wide: edge },
    { x0, z0: z1, x1, z1, wide: edge },
    { x0, z0, x1: x0, z1, wide: edge },
    { x0: x1, z0, x1, z1, wide: edge },
  ];
  // Along the right and the lower side of each part, up to the crossings. The
  // sides that lie on the edge have their street already.
  const seen = new Set<string>();
  for (const p of parts) {
    const right = p.x1 + near,
      low = p.y1 + near;
    if (right < x1 - edge / 2 - 0.01)
      found.push({
        x0: right,
        x1: right,
        z0: p.y0 - near,
        z1: p.y1 + near,
        wide,
      });
    if (low < z1 - edge / 2 - 0.01)
      found.push({ x0: p.x0 - near, x1: p.x1 + near, z0: low, z1: low, wide });
  }
  return found.filter((s) => {
    const key = [s.x0, s.z0, s.x1, s.z1].map((v) => v.toFixed(2)).join();
    return !seen.has(key) && seen.add(key);
  });
}

/** What to call each file. Where several share a name, the folder that tells them
 *  apart comes along: signal/…/test_notify.py. */
export function labels(paths: string[]): string[] {
  const ends = paths.map((path) => {
    const parts = path.split("/");
    return parts.map((_, i) => parts.slice(-i - 1).join("/"));
  });
  const uses = new Map<string, number>();
  for (const all of ends)
    for (const end of all) uses.set(end, (uses.get(end) ?? 0) + 1);
  return ends.map((all) => {
    const deep = all.findIndex((end) => uses.get(end) === 1);
    const parts = (all[deep] ?? all[all.length - 1]).split("/");
    const name = parts[parts.length - 1];
    if (parts.length === 1) return name;
    return parts[0] + (parts.length > 2 ? "/…/" : "/") + name;
  });
}

/** Gives every file a place. The same project always gives the same city. */
export function build(lots: Lot[], roads: Road[]): City {
  const files = lots.filter((l) => !l.store).length;
  // The side of an average plot: every margin follows from it.
  const plot = Math.sqrt((WIDTH * DEPTH) / Math.max(4, files));
  const margin = Math.min(3, 0.16 * plot),
    street = Math.min(2.2, 0.1 * plot);
  const label = (depth: number) =>
    depth === 1 ? Math.min(4.2, Math.max(1.8, 0.4 * plot)) : 0;
  const root = d3
    .hierarchy<Folder>(folders(lots), (f) => f.kids)
    .sum((f) =>
      f.lot === undefined
        ? 0
        : Math.sqrt(Math.min(1600, lots[f.lot].lines)) + 5,
    )
    .sort(
      (a, b) =>
        (b.value ?? 0) - (a.value ?? 0) || (a.data.path < b.data.path ? -1 : 1),
    );
  const placed = d3
    .treemap<Folder>()
    .size([WIDTH, DEPTH])
    .tile(d3.treemapSquarify.ratio(1))
    .paddingInner(street)
    .paddingOuter(margin)
    .paddingBottom((n) => margin + label(n.depth))(root);

  const most = Math.max(1, ...lots.map((l) => (l.store ? 0 : l.floors.length)));
  const tallest = Math.min(27, Math.max(9, 4.5 * plot));
  const height = (floors: number) =>
    Math.max(0.5, tallest * Math.pow(floors / most, 0.62));
  const called = labels(lots.map((l) => (l.store ? l.floors[0].name : l.path)));
  const buildings: Building[] = lots.map((lot, i) => ({
    ...lot,
    label: called[i],
    name: lot.store ? lot.floors[0].name : lot.path.split("/").pop()!,
    x: 0,
    z: 0,
    y: 0,
    w: 1,
    d: 1,
    h: 1,
    plot: { x: 0, z: 0, w: 1, d: 1 },
  }));
  const districts: District[] = [];
  const streets: Street[] = [];
  const middle = ([x, z]: [number, number]): [number, number] => [
    x - WIDTH / 2,
    z - DEPTH / 2,
  ];
  placed.each((n) => {
    if (n.children) {
      for (const s of between(n, n.children, street, margin)) {
        const [x0, z0] = middle([s.x0, s.z0]),
          [x1, z1] = middle([s.x1, s.z1]);
        streets.push({ ...s, x0, z0, x1, z1 });
      }
    }
    const x = (n.x0 + n.x1) / 2 - WIDTH / 2,
      z = (n.y0 + n.y1) / 2 - DEPTH / 2;
    const w = n.x1 - n.x0,
      d = n.y1 - n.y0;
    const ground = Math.min(5, n.depth) * STEP;
    if (n.data.lot === undefined) {
      if (n.depth)
        districts.push({
          path: n.data.path,
          name: n.data.name,
          depth: n.depth,
          x,
          z,
          y: ground,
          w,
          d,
          files: n.leaves().length,
        });
      return;
    }
    const b = buildings[n.data.lot];
    // A long thin plot gets a building of ordinary shape in its middle.
    const short = Math.max(0.12, Math.min(w, d) * 0.88);
    b.x = x;
    b.z = z;
    b.y = Math.min(5, n.depth - 1) * STEP;
    b.plot = { x, z, w, d };
    b.w = Math.max(0.12, Math.min(w * 0.88, short * 2.2));
    b.d = Math.max(0.12, Math.min(d * 0.88, short * 2.2));
    b.h = height(b.floors.length);
  });
  // Data stores stand together beside the city, like tanks at a harbour.
  const silos = buildings.filter((b) => b.store);
  const rows = Math.min(8, Math.max(3, Math.ceil(Math.sqrt(silos.length * 2))));
  const busiest = Math.max(1, ...silos.map((b) => b.lines));
  silos.forEach((b, i) => {
    b.w = b.d = 6;
    b.x = WIDTH / 2 + 12 + Math.floor(i / rows) * 9;
    b.z = ((i % rows) - (Math.min(rows, silos.length) - 1) / 2) * 9;
    b.h = 2.5 + 5.5 * Math.sqrt(b.lines / busiest);
  });
  const where = new Map<string, { building: number; floor: number }>();
  buildings.forEach((b, building) => {
    where.set(b.id, { building, floor: -1 });
    if (!b.store)
      b.floors.forEach((f, floor) => where.set(f.id, { building, floor }));
  });
  return {
    buildings,
    districts,
    roads,
    streets,
    where,
    width: WIDTH,
    depth: DEPTH,
    tallest,
  };
}

/** Places for every symbol, also for those that are no floor of their own. */
export function locate(city: City, graph: Atlas) {
  const byPath = new Map(city.buildings.map((b, i) => [b.path, i]));
  for (const n of graph.nodes) {
    if (city.where.has(n.id) || !n.path || n.is_external) continue;
    const building = byPath.get(n.path);
    if (building !== undefined) city.where.set(n.id, { building, floor: -1 });
  }
  return city;
}

export type Role =
  "changed" | "hit" | "test" | "route" | "in" | "out" | "area" | "home" | "own";
export type Arc = {
  from: number;
  to: number;
  role: Role;
  /** How many places in the code it stands for. */
  count?: number;
};
export type Scene = {
  /** What part each building plays. With none, the city shows its colours. */
  roles: Map<number, Role>;
  arcs: Arc[];
  /** Where people set out from: what was clicked, rather than the end that calls. */
  from?: Set<number>;
};
export const QUIET: Scene = { roles: new Map(), arcs: [] };

/** Links that lead to the same part of the project, and all the same way. */
export type Group = {
  key: string;
  name: string;
  /** Empty for the data stores. */
  path: string;
  role: Role;
  /** The buildings there, and which of the story's links lead to them. */
  members: number[];
  links: number[];
  count: number;
};
/** Sorts the links of what was clicked by the folders they lead to. A folder with many
 *  of them is opened up, as long as there are not too many groups to read. Of the
 *  groups, only the busiest have a name of their own, and one stands for the others. */
export function gather(
  city: City,
  { arcs, from }: Scene,
  most = 7,
  named = 3,
): Group[] {
  if (!from) return [];
  type Item = { i: number; link: number; parts: string[] };
  const sides = new Map<Role, Item[]>();
  const stores = new Map<Role, Item[]>();
  arcs.forEach((arc, link) => {
    if (from.has(arc.from) === from.has(arc.to)) return;
    const i = from.has(arc.from) ? arc.to : arc.from;
    const b = city.buildings[i];
    const side = b.store ? stores : sides;
    const parts = b.path.split("/").slice(0, -1);
    side.set(arc.role, [...(side.get(arc.role) ?? []), { i, link, parts }]);
  });
  const found: Group[] = [];
  const often = (items: Item[]) =>
    items.reduce((n, t) => n + (arcs[t.link].count ?? 1), 0);
  const add = (role: Role, path: string, name: string, items: Item[]) => {
    // The strongest link speaks for the group.
    items.sort((a, b) => often([b]) - often([a]));
    found.push({
      key: role + ":" + (path || name),
      name,
      path,
      role,
      members: [...new Set(items.map((t) => t.i))],
      links: items.map((t) => t.link),
      count: often(items),
    });
  };
  for (const [role, items] of sides) {
    let open = [{ depth: 0, items }];
    const done: typeof open = [];
    while (open.length) {
      open.sort((a, b) => b.items.length - a.items.length);
      const next = open.shift()!;
      const parts = new Map<string, Item[]>();
      for (const t of next.items) {
        const key = t.parts[next.depth] ?? "";
        parts.set(key, [...(parts.get(key) ?? []), t]);
      }
      const deeper = !parts.has("") || parts.size > 1;
      const room = open.length + done.length + parts.size <= most;
      if (deeper && (parts.size === 1 || (room && next.items.length > 3)))
        for (const [key, items] of parts)
          (key ? open : done).push({ depth: next.depth + 1, items });
      else done.push(next);
    }
    // The deepest folder that holds all of them.
    const paths = done.map(({ items }) => {
      const all = items.map((t) => t.parts);
      let same = 0;
      while (all[0][same] && all.every((p) => p[same] === all[0][same])) same++;
      return all[0].slice(0, same).join("/");
    });
    const names = labels(paths);
    const all = done
      .map(({ items }, n) => ({ items, path: paths[n], name: names[n] }))
      .sort((a, b) => often(b.items) - often(a.items));
    const rest = all.length > named + 1 ? all.splice(named) : [];
    for (const { items, path, name } of all)
      add(role, path, name || "top folder", items);
    if (rest.length)
      add(
        role,
        "",
        `${rest.length} other folders`,
        rest.flatMap((g) => g.items),
      );
  }
  for (const [role, items] of stores) add(role, "", "Data stores", items);
  return found;
}

/** What uses a building and what it uses. */
export function around(city: City, building: number, most = 40): Scene {
  const near = city.roads
    .filter((r) => r.from === building || r.to === building)
    .sort((a, b) => b.count - a.count)
    .slice(0, most);
  const roles = new Map<number, Role>();
  const arcs = near.map((r): Arc => {
    const role = r.from === building ? "out" : "in";
    roles.set(role === "out" ? r.to : r.from, role);
    return { from: r.from, to: r.to, role, count: r.count };
  });
  roles.set(building, "own");
  return { roles, arcs, from: new Set([building]) };
}

/** The buildings in a folder and in the folders inside it. */
export const inside = (city: City, folder: string) =>
  city.buildings.flatMap((b, i) =>
    !b.store && b.path.startsWith(folder + "/") ? [i] : [],
  );

/** What uses a folder and what it uses. One without neighbours shows its own links. */
export function aroundFolder(city: City, folder: string, most = 36): Scene {
  const within = new Set(inside(city, folder));
  const roles = new Map<number, Role>();
  const crossing = city.roads.filter(
    (r) => within.has(r.from) !== within.has(r.to),
  );
  const links = crossing.length
    ? crossing
    : city.roads.filter((r) => within.has(r.from) && within.has(r.to));
  const arcs = [...links]
    .sort((a, b) => b.count - a.count)
    .slice(0, most)
    .map((r): Arc => {
      const role = within.has(r.from) ? "out" : "in";
      if (crossing.length) roles.set(role === "out" ? r.to : r.from, role);
      return { from: r.from, to: r.to, role, count: r.count };
    });
  for (const i of within) roles.set(i, "home");
  return { roles, arcs, from: within };
}

/** The places a folder is linked with, the closest first, for the list beside it. */
export function neighbours(city: City, folder: string) {
  const within = new Set(inside(city, folder));
  const found = {
    in: new Map<number, number>(),
    out: new Map<number, number>(),
  };
  for (const r of city.roads) {
    if (within.has(r.from) === within.has(r.to)) continue;
    const [side, i] = within.has(r.from)
      ? [found.out, r.to]
      : [found.in, r.from];
    side.set(i, (side.get(i) ?? 0) + r.count);
  }
  const list = (m: Map<number, number>) =>
    [...m].sort((a, b) => b[1] - a[1]).map(([i, count]) => ({ i, count }));
  return { files: within.size, in: list(found.in), out: list(found.out) };
}

/** What a change breaks: the change, the way each API reaches it, and its tests. */
export function impact(
  city: City,
  story: {
    changed: string[];
    affected: string[];
    tests: string[];
    trails: string[][];
  },
): Scene {
  const roles = new Map<number, Role>();
  const at = (id: string) => city.where.get(id)?.building;
  const mark = (ids: string[], role: Role) => {
    for (const id of ids) {
      const b = at(id);
      if (b !== undefined) roles.set(b, role);
    }
  };
  mark(story.tests, "test");
  mark(story.affected, "hit");
  // A test that leads to the change is there to be run, not something it breaks.
  for (const b of roles.keys())
    if (city.buildings[b].layer === "test") roles.set(b, "test");
  mark(story.changed, "changed");
  const arcs = new Map<string, Arc>();
  const connect = (
    from: number | undefined,
    to: number | undefined,
    role: Role,
  ) => {
    if (from === undefined || to === undefined || from === to) return;
    const key = from + ">" + to;
    if (!arcs.has(key)) arcs.set(key, { from, to, role });
  };
  for (const trail of story.trails)
    trail.slice(1).forEach((id, i) => connect(at(trail[i]), at(id), "changed"));
  const changed = new Set(story.changed.map(at));
  for (const r of city.roads)
    if (changed.has(r.to) && roles.has(r.from) && arcs.size < 60)
      connect(r.from, r.to, roles.get(r.from) === "test" ? "test" : "hit");
  return { roles, arcs: [...arcs.values()] };
}

/** A route through the code, building by building. */
export function route(city: City, ids: string[]): Scene {
  const roles = new Map<number, Role>();
  const arcs: Arc[] = [];
  let last: number | undefined;
  for (const id of ids) {
    const b = city.where.get(id)?.building;
    if (b === undefined) continue;
    roles.set(b, "route");
    if (last !== undefined && last !== b)
      arcs.push({ from: last, to: b, role: "route" });
    last = b;
  }
  return { roles, arcs };
}

const FOLLOWED = new Set([
  "CALLS",
  "REFERS_TO",
  "ROUTES_TO",
  "EXECUTES",
  "PERFORMS",
  "CALLS_PROGRAM",
  "INSTANTIATES",
  "HTTP_CALLS",
  "READS",
  "WRITES",
]);
/** Everything a symbol sets in motion, a few calls deep. */
export function flow(city: City, graph: Atlas, start: string, deep = 4): Scene {
  const next = new Map<string, string[]>();
  for (const e of graph.edges)
    if (FOLLOWED.has(e.kind))
      next.set(e.src, [...(next.get(e.src) ?? []), e.dst]);
  // A class or a file stands for what is in it.
  const inside = graph.nodes.filter((n) => n.parent_id === start);
  let ring = [start, ...inside.map((n) => n.id)];
  const seen = new Set(ring);
  const roles = new Map<number, Role>();
  const arcs = new Map<string, Arc>();
  const home = city.where.get(start)?.building;
  if (home !== undefined) roles.set(home, "route");
  for (let i = 0; i < deep && ring.length && arcs.size < 48; i++) {
    const after: string[] = [];
    for (const id of ring)
      for (const to of next.get(id) ?? []) {
        const a = city.where.get(id)?.building,
          b = city.where.get(to)?.building;
        if (a !== undefined && b !== undefined && a !== b && arcs.size < 48) {
          roles.set(b, "route");
          arcs.set(a + ">" + b, { from: a, to: b, role: "route" });
        }
        if (!seen.has(to)) {
          seen.add(to);
          after.push(to);
        }
      }
    ring = after;
  }
  return { roles, arcs: [...arcs.values()] };
}
