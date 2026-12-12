import { OrbitViewport, type OrbitViewState } from "@deck.gl/core";
import type { Cell } from "./AtlasVisuals";

export type Point3 = [number, number, number];
export const overlayDepth = {
  depthCompare: "always",
  depthWriteEnabled: false,
} as const;
export function heightScale(cells: Cell[], extent: number[]) {
  const max = 0.12 * Math.max(...extent);
  const peak = cells.reduce(
    (v, c) => Math.max(v, c.node.metrics?.complexity ?? 0),
    1,
  );
  return (value = 0) =>
    max * Math.max(0.06, Math.sqrt(Math.max(0, value) / peak));
}

export function skylineCamera(
  width: number,
  height: number,
  extent: number[],
  tallest: number,
  pitch: number,
): OrbitViewState {
  const target: Point3 = [0, 0, tallest / 2];
  const rotationOrbit = -20;
  const viewport = new OrbitViewport({
    width: Math.max(1, width),
    height: Math.max(1, height),
    orthographic: true,
    rotationX: 90 - pitch,
    rotationOrbit,
    target,
    zoom: 0,
  });
  let dx = 1,
    dy = 1;
  for (const x of [-extent[0] / 2, extent[0] / 2])
    for (const y of [-extent[1] / 2, extent[1] / 2])
      for (const z of [0, tallest]) {
        const [px, py] = viewport.project([x, y, z]);
        dx = Math.max(dx, 2 * Math.abs(px - width / 2));
        dy = Math.max(dy, 2 * Math.abs(py - height / 2));
      }
  const zoom = Math.max(
    -5,
    Math.min(
      4,
      Math.log2(
        Math.max(0.01, Math.min((width - 48) / dx, (height - 48) / dy)),
      ),
    ),
  );
  return {
    target,
    zoom,
    rotationX: 90 - pitch,
    rotationOrbit,
    minZoom: -5,
    maxZoom: 4,
    minRotationX: 10,
    maxRotationX: 90,
  };
}

// Match ArcLayer's flat-space parabola so the arrow follows the projected arc tangent.
export function arcPoint(
  a: Point3,
  b: Point3,
  t: number,
  height: number,
): Point3 {
  const rise = Math.hypot(b[0] - a[0], b[1] - a[1]) * height;
  const u = b[2] > a[2] ? t : 1 - t;
  const z = rise
    ? Math.min(a[2], b[2]) +
      rise * Math.sqrt(u * (1 + ((b[2] - a[2]) / rise) ** 2 - u))
    : a[2] + (b[2] - a[2]) * t;
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, z];
}

export function roofLabels(
  cells: Cell[],
  view: OrbitViewport,
  roof: (value?: number) => number,
  selected: string,
  fitZoom: number,
) {
  const ctx = document.createElement("canvas").getContext("2d")!;
  ctx.font = "12px Avenir Next, system-ui, sans-serif";
  const priority = (c: Cell) =>
    c.node.kind === "domain"
      ? 0
      : ["module", "package"].includes(c.node.kind)
        ? 1
        : 2;
  const bySize = [...cells].sort(
    (a, b) => b.w * b.h - a.w * a.h || a.node.id.localeCompare(b.node.id),
  );
  const landmarks = new Set(
    bySize
      .filter((c) => c.node.is_entry_point || c.node.kind === "endpoint")
      .slice(0, 8)
      .map((c) => c.node.id),
  );
  const numbers = new Map(
    [...cells]
      .sort((a, b) => a.node.id.localeCompare(b.node.id))
      .map((c, i) => [c.node.id, i + 1]),
  );
  const ordered = [...bySize].sort(
    (a, b) =>
      Number(b.node.id === selected) - Number(a.node.id === selected) ||
      priority(a) - priority(b),
  );
  const boxes: number[][] = [];
  const extra = Math.floor(Math.max(0, 2 ** (view.zoom - fitZoom) - 1) * 12);
  return ordered.map((c, index) => {
    const number = numbers.get(c.node.id)!;
    const point: Point3 = [
      c.x + c.w / 2,
      c.y + c.h / 2,
      roof(c.node.metrics?.complexity),
    ];
    const [x, y] = view.project(point);
    const lift = Math.min(30, 5 + point[2] * 0.1);
    const name = c.node.name;
    const route = name.match(/^(\w+ )\/.*\/([^/]+)$/);
    const compact =
      name.length <= 18
        ? name
        : route && route[1].length + route[2].length <= 15
          ? route[1] + "/…/" + route[2]
          : name.slice(0, 8) + "…" + name.slice(-9);
    const width = Math.ceil(ctx.measureText(compact).width) + 14;
    const candidates = [
      [x - width / 2, y - lift - 20],
      [x - width / 2, y + 6],
      [x - width - 8, y - lift - 10],
      [x + 8, y - lift - 10],
    ];
    const eligible =
      c.node.id === selected ||
      priority(c) === 0 ||
      landmarks.has(c.node.id) ||
      view.zoom >= 3.95 ||
      index < extra;
    let placement = eligible
      ? candidates.find(
          ([l, t]) =>
            l >= 0 &&
            t >= 0 &&
            l + width <= view.width &&
            t + 20 <= view.height &&
            !boxes.some(
              ([a, b, r, d]) =>
                l < r + 2 && l + width > a - 2 && t < d + 2 && t + 20 > b - 2,
            ),
        )
      : undefined;
    if (!placement && c.node.id === selected)
      placement = [
        Math.max(0, Math.min(view.width - width, x - width / 2)),
        Math.max(0, Math.min(view.height - 20, y - lift - 20)),
      ];
    const label = placement ? compact : String(number);
    const pillWidth = placement
      ? width
      : Math.ceil(ctx.measureText(label).width) + 8;
    const [left, top] = placement ?? [x - pillWidth / 2, y - 10];
    boxes.push([left, top, left + pillWidth, top + 20]);
    return { c, point, number, label, x, y, left, top, width: pillWidth };
  });
}
