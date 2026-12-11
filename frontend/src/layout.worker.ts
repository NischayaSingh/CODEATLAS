import { hierarchy, treemap } from "d3-hierarchy";
export type Tile = { id: string; group: string; weight: number };
type Branch = { tile?: Tile; children?: Branch[] };
self.onmessage = ({
  data,
}: {
  data: { tiles: Tile[]; width: number; height: number };
}) => {
  const groups = new Map<string, Branch[]>();
  for (const tile of data.tiles) {
    if (!groups.has(tile.group)) groups.set(tile.group, []);
    groups.get(tile.group)!.push({ tile });
  }
  const root = hierarchy<Branch>({
    children: [...groups.values()].map((children) => ({ children })),
  }).sum((b) => (b.tile ? Math.sqrt(Math.max(5, b.tile.weight)) : 0));
  const pad = data.tiles.length > 150 ? 1 : 5;
  const layout = treemap<Branch>()
    .size([Math.max(40, data.width - 36), Math.max(40, data.height - 58)])
    .paddingInner(pad)
    .round(true)(root);
  self.postMessage(
    layout
      .leaves()
      .filter((d) => d.data.tile)
      .map((d) => ({
        id: d.data.tile!.id,
        x: d.x0 + 18 - data.width / 2,
        y: d.y0 + 18 - data.height / 2,
        w: d.x1 - d.x0,
        h: d.y1 - d.y0,
      })),
  );
};
