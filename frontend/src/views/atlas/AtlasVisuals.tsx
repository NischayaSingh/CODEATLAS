import React from "react";
import { api, type Node } from "../../lib/client";

export type Cell = {
  node: Node;
  x: number;
  y: number;
  w: number;
  h: number;
  color: number[];
};
const palette = [
  [85, 128, 168],
  [74, 139, 138],
  [149, 103, 138],
  [176, 133, 47],
  [184, 103, 79],
  [90, 138, 108],
  [125, 140, 96],
  [163, 90, 96],
];
export function territoryColor(index: number) {
  return palette[index % palette.length];
}
const shapes = {
  endpoint: '<rect x="2" y="6" width="20" height="12" rx="6"/>',
  database:
    '<path d="M3 6c0-5 18-5 18 0v12c0 5-18 5-18 0z"/><ellipse cx="12" cy="6" rx="9" ry="3"/>',
  cloud: '<path d="M6 19a5 5 0 0 1-1-10 7 7 0 0 1 13-1 5.6 5.6 0 0 1 0 11z"/>',
  pin: '<path d="M12 22S4 14 4 9a8 8 0 1 1 16 0c0 5-8 13-8 13z"/><circle cx="12" cy="9" r="2.5"/>',
};
export function glyph(n: Node) {
  if (n.kind === "endpoint") return "endpoint";
  if (["table", "database", "db", "datafile"].includes(n.kind))
    return "database";
  if (n.kind === "external_api") return "cloud";
  if (n.is_entry_point) return "pin";
}
export const iconImages = Object.fromEntries(
  Object.entries(shapes).map(([key, shape]) => [
    key,
    {
      url:
        "data:image/svg+xml," +
        encodeURIComponent(
          '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24" fill="#ece5d6" stroke="#343c47" stroke-width="1.7">' +
            shape +
            "</svg>",
        ),
      width: 32,
      height: 32,
    },
  ]),
);
export function fitLabels(cells: Cell[]) {
  const ctx = document.createElement("canvas").getContext("2d")!;
  return cells.flatMap((c) => {
    const icon = glyph(c.node);
    const name = c.node.name;
    for (let size = 14; size >= 10; size--) {
      const iconSpace = icon ? size + 4 : 0;
      // Four pixels of inset beyond the half-pixel territory stroke.
      const width = c.w - iconSpace - 9;
      const height = c.h - 9;
      if (width <= 0 || height < size * 1.1) continue;
      ctx.font = size + "px Avenir Next, system-ui, sans-serif";
      const fullWidth = ctx.measureText(name).width;
      if (fullWidth <= width)
        return [
          { ...c, icon, size, iconSpace, textWidth: fullWidth, label: name },
        ];
      if (size !== 10) continue;
      const lines = [""];
      const pieces = name.match(/[^/_.:\s-]+|[/_.:\s-]+/gu) ?? [];
      for (const piece of pieces) {
        const last = lines.length - 1;
        if (ctx.measureText(lines[last] + piece).width <= width)
          lines[last] += piece;
        else if (ctx.measureText(piece.trimStart()).width <= width)
          lines.push(piece.trimStart());
        else return [];
      }
      const visible = lines.map((line) => line.trimEnd()).filter(Boolean);
      if (visible.length && visible.length * size * 1.1 <= height)
        return [
          {
            ...c,
            icon,
            size,
            iconSpace,
            textWidth: Math.max(
              ...visible.map((line) => ctx.measureText(line).width),
            ),
            label: visible.join("\n"),
          },
        ];
    }
    return [];
  });
}

export function AtlasBreadcrumb({
  repo,
  selected,
  lookup,
  onSelect,
}: {
  repo?: string;
  selected: string;
  lookup: Map<string, Node>;
  onSelect: (node: Node) => void;
}) {
  const [path, setPath] = React.useState<Node[]>([]);
  React.useEffect(() => {
    const controller = new AbortController();
    setPath([]);
    async function trace() {
      const seen = new Set<string>();
      const nodes: Node[] = [];
      let id = selected;
      while (id && !seen.has(id) && !controller.signal.aborted) {
        seen.add(id);
        let node = lookup.get(id);
        if (!node && repo)
          node = (
            await api.GET("/nodes/{node_id}", {
              params: { path: { node_id: id }, query: { repo } },
              signal: controller.signal,
            })
          ).data;
        if (!node) break;
        nodes.unshift(node);
        id = node.parent_id ?? "";
      }
      if (!controller.signal.aborted) setPath(nodes);
    }
    void trace().catch(() => {
      if (!controller.signal.aborted && lookup.has(selected))
        setPath([lookup.get(selected)!]);
    });
    return () => controller.abort();
  }, [repo, selected, lookup]);
  const crumb = (node: Node) => (
    <button key={node.id} title={node.name} onClick={() => onSelect(node)}>
      <small>{node.kind === "package" ? "Module" : node.kind}</small>{" "}
      {node.name}
    </button>
  );
  return (
    <nav className="atlas-breadcrumb" aria-label="Map selection path">
      {path.length ? (
        <>
          {crumb(path[0])}
          {path.length > 2 && (
            <details>
              <summary
                aria-label="Intermediate ancestors"
                title="Intermediate ancestors"
              >
                …
              </summary>
              <div>{path.slice(1, -1).map(crumb)}</div>
            </details>
          )}
          {path.length > 1 && (
            <>
              <span aria-hidden="true">›</span>
              {crumb(path[path.length - 1])}
            </>
          )}
        </>
      ) : (
        "Atlas"
      )}
    </nav>
  );
}
export function MiniMap({
  cells,
  w,
  h,
  selected,
}: {
  cells: Cell[];
  w: number;
  h: number;
  selected: string;
}) {
  const ref = React.useRef<HTMLCanvasElement>(null);
  React.useEffect(() => {
    const ctx = ref.current?.getContext("2d");
    if (!ctx || !w || !h) return;
    ctx.clearRect(0, 0, 128, 64);
    ctx.save();
    ctx.scale(128 / w, 64 / h);
    ctx.translate(w / 2, h / 2);
    for (const c of cells) {
      ctx.fillStyle = "rgba(" + c.color.join(",") + ",0.30)";
      ctx.fillRect(c.x, c.y, c.w, c.h);
    }
    const c = cells.find((c) => c.node.id === selected);
    if (c) {
      ctx.strokeStyle = "#b0852f";
      ctx.lineWidth = w / 100;
      ctx.strokeRect(c.x, c.y, c.w, c.h);
    }
    ctx.restore();
  }, [cells, w, h, selected]);
  return (
    <canvas
      className="atlas-mini"
      ref={ref}
      width={128}
      height={64}
      role="img"
      aria-label="Territory overview with selected territory outlined"
    />
  );
}
