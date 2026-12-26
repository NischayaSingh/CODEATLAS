import type { Atlas, Node } from "./client";

export type Found = { node: Node; line?: number; note: string };

const INSIDE = "CONTAINS";

/**
 * Where to look when someone opens the code of an item.
 *
 * A table or an outside service has no code of its own, so this is the place that
 * uses it. A folder or domain is many files, so this is the one used most.
 */
export function nearestCode(graph: Atlas, node: Node): Found | undefined {
  if (node.path) return { node, note: "" };
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const children = new Map<string, Node[]>();
  for (const n of graph.nodes) {
    if (!n.parent_id) continue;
    const list = children.get(n.parent_id) ?? [];
    list.push(n);
    children.set(n.parent_id, list);
  }
  const files = new Map<string, Node>();
  const waiting = [node.id];
  const seen = new Set(waiting);
  for (const id of waiting) {
    const below = [...(children.get(id) ?? [])];
    for (const e of graph.edges)
      if (e.kind === INSIDE && e.src === id && byId.has(e.dst))
        below.push(byId.get(e.dst)!);
    for (const n of below) {
      if (seen.has(n.id)) continue;
      seen.add(n.id);
      if (n.path) files.set(n.id, n);
      else waiting.push(n.id);
    }
  }
  if (files.size) {
    const use = (n: Node) =>
      (n.layer === "test" ? -1e6 : 0) + (n.metrics?.fan_in ?? 0);
    const best = [...files.values()].sort((a, b) => use(b) - use(a))[0];
    return {
      node: best,
      note:
        node.name +
        " is a group of files. This is the one other code uses most.",
    };
  }
  const uses = graph.edges
    .filter(
      (e) => e.kind !== INSIDE && (e.dst === node.id || e.src === node.id),
    )
    .map((e) => ({
      edge: e,
      at: byId.get(e.dst === node.id ? e.src : e.dst),
    }))
    .filter((u) => u.at?.path)
    .sort(
      (a, b) => Number(a.at!.layer === "test") - Number(b.at!.layer === "test"),
    );
  if (!uses.length) return undefined;
  const { edge, at } = uses[0];
  const proof = (edge.evidence ?? []).find((v) => v.path === at!.path);
  return {
    node: at!,
    line: proof?.line,
    note: node.name + " has no code of its own. This is a place that uses it.",
  };
}
