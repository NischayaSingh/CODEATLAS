import type { Edge, Node } from "../../lib/client";
import { selectionRectangle } from "./atlasLayout";

type Rect = {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  more: number;
};
type Point = [number, number];

export function edgeEndpoint(
  id: string,
  level: number,
  rectangles: ReadonlyMap<string, Rect>,
  nodes: ReadonlyMap<string, Node>,
) {
  const nearest = selectionRectangle(id, rectangles, nodes);
  if (nearest?.more || level === 3) return nearest;
  const domain = nodes.get(id)?.domain_id;
  if (level === 0 && domain && rectangles.has(domain))
    return rectangles.get(domain);
  const kinds = [["domain"], ["package", "module"], ["file", "module"]][level];
  const seen = new Set<string>();
  let node = nodes.get(id);
  while (node && !seen.has(node.id)) {
    seen.add(node.id);
    if (kinds.includes(node.kind) && rectangles.has(node.id))
      return rectangles.get(node.id);
    node = nodes.get(node.parent_id);
  }
  return nearest;
}

function port(rect: Rect, other: Rect, fraction: number): Point {
  const dx = other.x + other.w / 2 - rect.x - rect.w / 2;
  const dy = other.y + other.h / 2 - rect.y - rect.h / 2;
  if (Math.abs(dx) * rect.h >= Math.abs(dy) * rect.w)
    return [rect.x + (dx > 0 ? rect.w : 0), rect.y + rect.h * fraction];
  return [rect.x + rect.w * fraction, rect.y + (dy > 0 ? rect.h : 0)];
}

export function edgeGeometry(
  edges: Edge[],
  rectangles: ReadonlyMap<string, Rect>,
  nodes: ReadonlyMap<string, Node>,
  level: number,
  selected: string,
  hovered: string,
  scale: number,
) {
  const resolve = (id: string) => edgeEndpoint(id, level, rectangles, nodes);
  const bundles = new Map<string, { e: Edge; source: Rect; target: Rect }>();
  for (const edge of edges) {
    const source = resolve(edge.src),
      target = resolve(edge.dst);
    if (!source || !target || source === target) continue;
    if (
      level === 3 &&
      ![selected, hovered].some(
        (id) =>
          id &&
          (id === edge.src ||
            id === edge.dst ||
            id === source.id ||
            id === target.id),
      )
    )
      continue;
    const key = level === 3 ? edge.id : JSON.stringify([source.id, target.id]);
    const bundle = bundles.get(key);
    if (bundle) {
      bundle.e.weight += edge.weight;
      bundle.e.confidence = Math.max(bundle.e.confidence, edge.confidence);
    } else
      bundles.set(key, {
        e: { ...edge, id: key, src: source.id, dst: target.id },
        source,
        target,
      });
  }
  const ordered = Array.from(bundles.values()).sort(
    (a, b) => b.e.weight - a.e.weight || a.e.id.localeCompare(b.e.id),
  );
  return (level === 3 ? ordered.slice(0, 150) : ordered).map(
    ({ e, source, target }) => {
      // Offset opposing ports so touching territories still have a visible connection.
      const a = port(source, target, 0.4),
        b = port(target, source, 0.6);
      const dx = b[0] - a[0],
        dy = b[1] - a[1],
        length = Math.hypot(dx, dy);
      const bend = Math.min(0.16, 32 / (length || 1));
      const path: Point[] = Array.from({ length: 13 }, (_, i) => {
        const t = i / 12,
          offset = 4 * t * (1 - t) * bend;
        if (i === 12) return b;
        return [a[0] + dx * t - dy * offset, a[1] + dy * t + dx * offset];
      });
      const prev = path[path.length - 2],
        angle = Math.atan2(b[1] - prev[1], b[0] - prev[0]);
      const wing = (turn: number): Point => [
        b[0] - (6 * Math.cos(angle + turn)) / scale,
        b[1] - (6 * Math.sin(angle + turn)) / scale,
      ];
      return { e, path, arrow: [wing(-0.5), b, wing(0.5)] };
    },
  );
}
