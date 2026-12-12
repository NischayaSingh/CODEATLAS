// Pure data and geometry for the 3D map: what to show, where it sits in space,
// how it projects to the screen and where each name goes. No DOM access.
import type { Atlas, Node } from "../../lib/client";
import type { components } from "../../api/schema";

export type Detail = "components" | "files" | "symbols";
export type Item = {
  id: string;
  name: string;
  full: string;
  tier: string;
  kind: string;
  nodeId: string;
  paths: string[];
  weight: number;
};
export type LinkKind = "call" | "data" | "route";
export type Link = { src: string; dst: string; kind: LinkKind; count: number };
export type Scene = { items: Item[]; links: Link[] };
export type Vec = [number, number, number];
export type Plane = { tier: string; y: number; w: number; d: number };
export type Camera = {
  yaw: number;
  pitch: number;
  zoom: number;
  panX: number;
  panY: number;
};
export type Projected = { x: number; y: number; depth: number; scale: number };

export const TIER_ORDER = [
  "entry",
  "interface",
  "service",
  "data",
  "shared",
  "stores",
  "external",
];
export const TIER_NAMES: Record<string, string> = {
  entry: "Entry points",
  interface: "Interface",
  service: "Business logic",
  data: "Data access",
  shared: "Shared definitions",
  stores: "Data stores",
  external: "External systems",
};

const STORES = new Set(["table", "datafile", "common_block"]);
const ENTRIES = new Set(["endpoint", "cics_txn", "jcl_job"]);
const SYMBOLS = new Set([
  "function",
  "method",
  "paragraph",
  "class",
  "program",
  "copybook",
  "jcl_step",
  ...ENTRIES,
  ...STORES,
]);
const LAYER_TIERS: Record<string, string> = {
  api: "interface",
  data: "data",
  util: "shared",
  service: "service",
};

function linkKind(kind: string): LinkKind {
  if (["READS", "WRITES", "MAPS_TO", "COPIES"].includes(kind)) return "data";
  if (["ROUTES_TO", "EXECUTES", "HTTP_CALLS"].includes(kind)) return "route";
  return "call";
}

export function fromArchitecture(
  model: components["schemas"]["Architecture"],
): Scene {
  return {
    items: model.components.map((c) => ({
      id: c.id,
      name: c.label,
      full: c.label + (c.detail ? " · " + c.detail : ""),
      tier: c.tier,
      kind: c.kind,
      nodeId: c.node_id ?? "",
      paths: c.paths ?? [],
      weight: c.complexity ?? 0,
    })),
    links: model.links.map((l) => ({
      src: l.src,
      dst: l.dst,
      count: l.count,
      kind: linkKind(l.kinds[0] ?? "CALLS"),
    })),
  };
}

/** Files or individual symbols, with the edges between them added up. */
export function fromGraph(
  graph: Atlas,
  detail: "files" | "symbols",
  tierOfPath: Map<string, string>,
  tests: boolean,
): Scene {
  const items = new Map<string, Item>();
  const unit = new Map<string, string>();
  const testPaths = new Set(
    graph.nodes.filter((n) => n.layer === "test").map((n) => n.path),
  );
  const tierOf = (n: Node) =>
    STORES.has(n.kind)
      ? "stores"
      : (tierOfPath.get(n.path ?? "") ?? LAYER_TIERS[n.layer] ?? "service");
  const add = (id: string, n: Node, name: string, full: string) => {
    if (!items.has(id))
      items.set(id, {
        id,
        name,
        full,
        tier:
          detail === "symbols" && (ENTRIES.has(n.kind) || n.is_entry_point)
            ? "entry"
            : tierOf(n),
        kind: n.kind,
        nodeId: n.id,
        paths: n.path ? [n.path] : [],
        weight:
          detail === "files"
            ? (n.metrics?.sloc ?? 0)
            : (n.metrics?.complexity ?? 0),
      });
  };
  const order = ["program", "copybook", "jcl_job", "module", "class"];
  const rank = (n: Node) => order.indexOf(n.kind) + 1 || order.length + 1;
  const files = new Map<string, Node>();
  for (const n of graph.nodes) {
    if (!tests && n.path && testPaths.has(n.path)) continue;
    if (STORES.has(n.kind)) {
      add(n.id, n, n.name, n.qualname || n.name);
      unit.set(n.id, n.id);
    } else if (n.is_external || !n.path) continue;
    else if (detail === "symbols") {
      if (!SYMBOLS.has(n.kind) && !n.is_entry_point) continue;
      add(n.id, n, n.name, (n.qualname || n.name) + " · " + n.path);
      unit.set(n.id, n.id);
    } else {
      unit.set(n.id, "file:" + n.path);
      const best = files.get(n.path);
      if (!best || rank(n) < rank(best)) files.set(n.path, n);
    }
  }
  for (const [path, n] of files)
    add("file:" + path, n, path.split("/").pop()!, path);

  const links = new Map<string, Link>();
  for (const e of graph.edges) {
    if (e.kind === "CONTAINS" || e.kind === "CO_CHANGES") continue;
    const src = unit.get(e.src),
      dst = unit.get(e.dst);
    if (!src || !dst || src === dst) continue;
    const key = src + "\n" + dst;
    const old = links.get(key);
    if (old) old.count += e.weight ?? 1;
    else
      links.set(key, {
        src,
        dst,
        count: e.weight ?? 1,
        kind: linkKind(e.kind),
      });
  }
  // A store nothing on screen touches would only be noise.
  const used = new Set([...links.values()].flatMap((l) => [l.src, l.dst]));
  return {
    items: [...items.values()].filter(
      (i) => !STORES.has(i.kind) || used.has(i.id),
    ),
    links: [...links.values()],
  };
}

function within(scene: Scene, ids: Set<string>): Scene {
  return {
    items: scene.items.filter((i) => ids.has(i.id)),
    links: scene.links.filter((l) => ids.has(l.src) && ids.has(l.dst)),
  };
}

/** One node and everything directly connected to it. */
export function neighbourhood(scene: Scene, id: string): Scene {
  const ids = new Set([id]);
  for (const l of scene.links) {
    if (l.src === id) ids.add(l.dst);
    if (l.dst === id) ids.add(l.src);
  }
  return within(scene, ids);
}

/** Keep names readable: at most `max` nodes, the most connected first. */
export function limit(scene: Scene, max: number, keep: string): Scene {
  if (scene.items.length <= max) return scene;
  const degree = new Map<string, number>();
  for (const l of scene.links)
    for (const id of [l.src, l.dst]) degree.set(id, (degree.get(id) ?? 0) + 1);
  const must = new Set(
    keep ? neighbourhood(scene, keep).items.map((i) => i.id) : [],
  );
  const chosen = [...scene.items]
    .sort(
      (a, b) =>
        Number(must.has(b.id)) - Number(must.has(a.id)) ||
        (degree.get(b.id) ?? 0) - (degree.get(a.id) ?? 0) ||
        a.id.localeCompare(b.id),
    )
    .slice(0, max);
  return within(scene, new Set(chosen.map((i) => i.id)));
}

/** Everything reachable from `start`, following links one way. */
export function reach(links: Link[], start: string, forward: boolean) {
  const next = new Map<string, string[]>();
  for (const l of links) {
    const [from, to] = forward ? [l.src, l.dst] : [l.dst, l.src];
    next.set(from, [...(next.get(from) ?? []), to]);
  }
  const seen = new Set<string>();
  const todo = [start];
  while (todo.length)
    for (const to of next.get(todo.pop()!) ?? [])
      if (!seen.has(to) && to !== start) {
        seen.add(to);
        todo.push(to);
      }
  return seen;
}

// Grid cells in world units, which are screen pixels at zoom 1. A large map
// packs tighter; a row of depth shows as about 25 px at the default tilt.
export const cellFor = (nodes: number) =>
  nodes > 30 ? { x: 122, z: 66 } : { x: 175, z: 80 };
const FLOOR_GAP = 46;

/** The column count whose building fills a view of this shape best. */
function columnsFor(
  counts: number[],
  width: number,
  height: number,
  cell: number,
) {
  let best = 1,
    score = 0;
  for (let columns = 1; columns <= Math.max(1, ...counts); columns++) {
    const tall = counts.reduce(
      (sum, n) => sum + Math.ceil(n / columns) * 25 + FLOOR_GAP,
      0,
    );
    const fits = Math.min(
      Math.max(1, width - 130) / (columns * cell),
      Math.max(1, height - 110) / tall,
    );
    if (fits > score) {
      score = fits;
      best = columns;
    }
  }
  return { columns: best, zoom: score };
}

/** Each tier is a floor; nodes stand on it in a staggered grid. */
export function layout(scene: Scene, width = 1000, height = 600, pitch = 0.42) {
  const rows = TIER_ORDER.map((tier) => ({
    tier,
    items: scene.items.filter((i) => i.tier === tier),
  })).filter((r) => r.items.length);
  let cell = cellFor(scene.items.length);
  const best = columnsFor(
    rows.map((r) => r.items.length),
    width,
    height,
    cell.x,
  );
  // Too big to read in one screen: fill the width and let people pan down.
  const crowded = best.zoom < 0.75;
  const columns = crowded
    ? Math.max(2, Math.floor((width - 90) / cell.x))
    : best.columns;
  // A big map is seen more from above and nearly head on, so its rows stay
  // apart and in line. That is what keeps every name next to its node.
  const view = crowded ? { yaw: -0.08, pitch: 0.62 } : { yaw: -0.38, pitch };
  if (crowded) cell = { x: cell.x, z: 76 };
  const position = new Map<string, Vec>();
  const near = new Map<string, string[]>();
  for (const l of scene.links) {
    near.set(l.src, [...(near.get(l.src) ?? []), l.dst]);
    near.set(l.dst, [...(near.get(l.dst) ?? []), l.src]);
  }
  // Equal floors read as one building.
  const widest = Math.max(
    3,
    ...rows.map((r) => Math.min(columns, r.items.length)),
  );
  const depths = rows.map((r) => Math.ceil(r.items.length / columns) * cell.z);
  // Floors are spaced so one never hides the next at the default tilt.
  const heights: number[] = [];
  depths.forEach((d, i) =>
    heights.push(
      i
        ? heights[i - 1] -
            ((depths[i - 1] + d) / 2) * Math.tan(view.pitch) -
            FLOOR_GAP
        : 0,
    ),
  );
  const middle = (heights[0] + heights[heights.length - 1]) / 2 || 0;
  const planes: Plane[] = rows.map((row, level) => ({
    tier: row.tier,
    y: heights[level] - middle,
    w: widest * cell.x + cell.x / 2 + 40,
    d: depths[level] + 20,
  }));
  const place = () =>
    rows.forEach((row, level) => {
      const n = row.items.length;
      const deep = Math.ceil(n / columns);
      row.items.forEach((item, i) => {
        const line = Math.floor(i / columns);
        const inLine = Math.min(columns, n - line * columns);
        position.set(item.id, [
          (i % columns) * cell.x -
            ((inLine - 1) * cell.x) / 2 +
            (deep > 1 ? (line % 2 ? 1 : -1) * (cell.x / 4) : 0),
          planes[level].y,
          line * cell.z - ((deep - 1) * cell.z) / 2,
        ]);
      });
    });
  place();
  // Move connected nodes under one another so fewer links cross.
  for (let pass = 0; pass < 4; pass++) {
    for (const row of rows) {
      const score = new Map(
        row.items.map((i) => {
          const xs = (near.get(i.id) ?? []).flatMap((id) => {
            const p = position.get(id);
            return p ? [p[0]] : [];
          });
          return [
            i.id,
            xs.length
              ? xs.reduce((a, b) => a + b, 0) / xs.length
              : position.get(i.id)![0],
          ];
        }),
      );
      row.items.sort((a, b) => score.get(a.id)! - score.get(b.id)!);
    }
    place();
  }
  const radius = Math.max(
    300,
    ...[...position.values()].map((p) => Math.hypot(...p)),
  );
  return { position, planes, radius, crowded, view };
}

export function project(
  [x, y, z]: Vec,
  camera: Camera,
  width: number,
  height: number,
  radius: number,
): Projected {
  const cy = Math.cos(camera.yaw),
    sy = Math.sin(camera.yaw),
    cp = Math.cos(camera.pitch),
    sp = Math.sin(camera.pitch);
  const x1 = x * cy + z * sy,
    z1 = z * cy - x * sy;
  const y2 = y * cp + z1 * sp,
    depth = z1 * cp - y * sp;
  const distance = radius * 3.2;
  const scale = (distance / Math.max(distance * 0.25, distance + depth)) * 1;
  return {
    x: width / 2 + camera.panX + x1 * scale * camera.zoom,
    y: height / 2 + camera.panY - y2 * scale * camera.zoom,
    depth,
    scale: scale * camera.zoom,
  };
}

/** Zoom and pan that put every node inside the view. */
export function fit(
  points: Vec[],
  yaw: number,
  pitch: number,
  width: number,
  height: number,
  radius: number,
): Camera {
  const flat = { yaw, pitch, zoom: 1, panX: 0, panY: 0 };
  if (!points.length) return flat;
  const seen = points.map((p) => project(p, flat, width, height, radius));
  const xs = seen.map((p) => p.x - width / 2),
    ys = seen.map((p) => p.y - height / 2);
  const left = Math.min(...xs),
    right = Math.max(...xs),
    top = Math.min(...ys),
    bottom = Math.max(...ys);
  // Leave room for the names around the outermost nodes.
  const zoom = Math.max(
    0.08,
    Math.min(
      1.5,
      (width - 130) / Math.max(1, right - left),
      (height - 110) / Math.max(1, bottom - top),
    ),
  );
  return {
    yaw,
    pitch,
    zoom,
    panX: (-(left + right) / 2) * zoom,
    // Sit a little high: the legend occupies the bottom edge.
    panY: (-(top + bottom) / 2) * zoom - 14,
  };
}

export type Anchor = {
  id: string;
  x: number;
  y: number;
  r: number;
  w: number;
  h: number;
};
export type Box = { x: number; y: number; w: number; h: number };

/**
 * Give every anchor a label that overlaps no other label and no node.
 * `memory` keeps a label on the same side while the camera moves.
 */
export function placeLabels(
  anchors: Anchor[],
  memory: Map<string, number>,
  blocked: Box[] = [],
  bounds?: Box,
) {
  const cell = 80;
  const grid = new Map<string, Box[]>();
  const cells = (b: Box) => {
    const keys: string[] = [];
    for (let i = Math.floor(b.x / cell); i <= (b.x + b.w) / cell; i++)
      for (let j = Math.floor(b.y / cell); j <= (b.y + b.h) / cell; j++)
        keys.push(i + ":" + j);
    return keys;
  };
  const free = (b: Box) =>
    cells(b).every((k) =>
      (grid.get(k) ?? []).every(
        (o) =>
          b.x >= o.x + o.w + 1 ||
          b.x + b.w + 1 <= o.x ||
          b.y >= o.y + o.h + 1 ||
          b.y + b.h + 1 <= o.y,
      ),
    );
  const take = (b: Box) => {
    for (const k of cells(b)) grid.set(k, [...(grid.get(k) ?? []), b]);
  };
  blocked.forEach(take);
  for (const a of anchors)
    take({ x: a.x - a.r, y: a.y - a.r, w: a.r * 2, h: a.r * 2 });
  const out = new Map<string, Box>();
  for (const a of anchors) {
    const candidate = (i: number): Box => {
      const box = (x: number, y: number) => ({ x, y, w: a.w, h: a.h });
      const mid = a.x - a.w / 2;
      if (i === 0) return box(mid, a.y + a.r + 2);
      if (i === 1) return box(mid, a.y - a.r - a.h - 2);
      if (i === 2) return box(a.x + a.r + 4, a.y - a.h / 2);
      if (i === 3) return box(a.x - a.r - a.w - 4, a.y - a.h / 2);
      // Then walk outwards, below and above in turn.
      const step = i - 4;
      const ring = Math.floor(step / 6) + 1;
      const side = step % 2 ? -1 : 1;
      const shift = [0, -0.75, 0.75][Math.floor((step % 6) / 2)];
      return box(
        mid + shift * a.w,
        a.y + side * (a.r + 2 + ring * (a.h + 2)) - (side < 0 ? a.h : 0),
      );
    };
    const inside = (b: Box) =>
      !bounds ||
      (b.x >= bounds.x &&
        b.y >= bounds.y &&
        b.x + b.w <= bounds.x + bounds.w &&
        b.y + b.h <= bounds.y + bounds.h);
    const open = (i: number) => {
      const b = candidate(i);
      return inside(b) && free(b);
    };
    // A node outside the view needs a name, not a place inside it.
    const seen =
      !bounds ||
      (a.x >= bounds.x &&
        a.x <= bounds.x + bounds.w &&
        a.y >= bounds.y &&
        a.y <= bounds.y + bounds.h);
    let choice = memory.get(a.id) ?? 0;
    if (!seen) {
      choice = 0;
      while (choice < 4000 && !free(candidate(choice))) choice++;
    } else if (!open(choice)) {
      // Prefer a free spot in view; leave the view only when it is full.
      choice = 0;
      while (choice < 700 && !open(choice)) choice++;
      if (choice === 700) {
        choice = 0;
        while (choice < 4000 && !free(candidate(choice))) choice++;
      }
    }
    memory.set(a.id, choice);
    const box = candidate(choice);
    take(box);
    out.set(a.id, box);
  }
  return out;
}
