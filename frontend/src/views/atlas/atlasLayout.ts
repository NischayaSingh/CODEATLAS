import { hierarchy, treemap } from "d3-hierarchy";
type Tile = {
  id: string;
  group: string;
  path: string;
  name: string;
  weight: number;
  /** Who gets a tile when there is not room for all: the highest first. */
  rank?: number;
  container: boolean;
};
type Branch = { tile?: Tile; children?: Branch[]; more?: number };
export function layoutTerritories(data: {
  tiles: Tile[];
  width: number;
  height: number;
}) {
  const width = Math.max(1, data.width - 32),
    height = Math.max(1, data.height - 32);
  const inOrder = (a: Tile, b: Tile) =>
    a.group.localeCompare(b.group) ||
    a.path.localeCompare(b.path) ||
    a.name.localeCompare(b.name) ||
    a.id.localeCompare(b.id);
  const ranked = [...data.tiles].sort(
    (a, b) => (b.rank ?? b.weight) - (a.rank ?? a.weight) || inOrder(a, b),
  );
  let limit = Math.min(
    ranked.length,
    Math.max(1, Math.floor((width * height) / (96 * 48))),
  );
  while (limit > 0) {
    const groups = new Map<string, Branch[]>();
    const all = ranked.length <= limit;
    for (const tile of ranked.slice(0, all ? limit : limit - 1).sort(inOrder)) {
      const group = groups.get(tile.group) ?? [];
      group.push({ tile, more: 0 });
      groups.set(tile.group, group);
    }
    // One last tile stands for all that did not get their own.
    const rest = all ? [] : ranked.slice(limit - 1).sort(inOrder);
    const root = hierarchy<Branch>({
      children: [
        ...[...groups.values()].map((children) => ({ children })),
        ...(rest.length
          ? [{ children: [{ tile: rest[0], more: rest.length }] }]
          : []),
      ],
    }).sum((b) =>
      b.tile ? Math.max(1, Math.min(4, Math.sqrt(b.tile.weight / 20))) : 0,
    );
    const layout = treemap<Branch>().size([width, height]).round(true)(root);
    const result = layout.leaves().map((d) => ({
      id: d.data.tile!.id,
      x: d.x0,
      y: d.y0,
      w: d.x1 - d.x0,
      h: d.y1 - d.y0,
      more: d.data.more ?? 0,
      members: d.data.more ? rest.map((t) => t.id) : [],
      container: d.data.tile!.container,
    }));
    if (
      limit === 1 ||
      result.every(
        (t) =>
          t.w >= (t.container && !t.more ? 144 : 80) &&
          t.h >= (t.container && !t.more ? 88 : 34),
      )
    ) {
      return result;
    }
    limit = Math.max(1, Math.floor(limit * 0.75));
  }
  return [];
}

export function indexRectangles<T extends { id: string; members: string[] }>(
  tiles: T[],
  aliases: Map<string, string>,
) {
  const rectangles = new Map<string, T>();
  for (const tile of tiles) {
    rectangles.set(tile.id, tile);
    for (const id of tile.members) rectangles.set(id, tile);
  }
  for (const [id, target] of aliases) {
    const rectangle = rectangles.get(target);
    if (rectangle) rectangles.set(id, rectangle);
  }
  return rectangles;
}

export function selectionRectangle<T>(
  id: string,
  rectangles: ReadonlyMap<string, T>,
  nodes: ReadonlyMap<string, { parent_id?: string | null }>,
) {
  const seen = new Set<string>();
  while (id && !seen.has(id)) {
    const rectangle = rectangles.get(id);
    if (rectangle) return rectangle;
    seen.add(id);
    id = nodes.get(id)?.parent_id ?? "";
  }
}
