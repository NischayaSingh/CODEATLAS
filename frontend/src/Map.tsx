import React from "react";
import DeckGL from "@deck.gl/react";
import { OrbitView, OrthographicView } from "@deck.gl/core";
import { PolygonLayer, PathLayer, TextLayer } from "@deck.gl/layers";
import { hierarchy, treemap } from "d3-hierarchy";
import type { Atlas, Node } from "./client";

const colors = [
  [46, 99, 84],
  [54, 85, 107],
  [89, 78, 104],
  [107, 94, 64],
  [59, 98, 107],
];
type Cell = {
  node: Node;
  x: number;
  y: number;
  w: number;
  h: number;
  color: number[];
};
export default function MapView({
  data,
  selected,
  highlighted,
  values,
  onSelect,
  level,
  onLevel,
}: {
  data: Atlas;
  selected: string;
  highlighted: string[];
  values: Record<string, string | number>;
  onSelect: (n: Node) => void;
  level: number;
  onLevel: (l: number) => void;
}) {
  const [skyline, sky] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  const [size, resize] = React.useState([900, 600]);
  React.useEffect(() => {
    const ob = new ResizeObserver(([e]) =>
      resize([e.contentRect.width, e.contentRect.height]),
    );
    if (ref.current) ob.observe(ref.current);
    return () => ob.disconnect();
  }, []);
  const [w, h] = size;
  const cells = React.useMemo(() => {
    type Branch = { node?: Node; children?: Branch[] };
    const groups = new Map<string, Branch[]>();
    for (const n of data.nodes) {
      const key = n.domain_id || n.id;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key)!.push({ node: n });
    }
    const tree = hierarchy<Branch>({
      children: [...groups.values()].map((children) => ({ children })),
    }).sum((d) =>
      d.node ? Math.sqrt(Math.max(5, d.node.metrics?.sloc ?? 1)) : 0,
    );
    const root = treemap<Branch>()
      .size([Math.max(w - 48, 50), Math.max(h - 60, 50)])
      .paddingInner(5)
      .round(true)(tree);
    return root
      .leaves()
      .filter((d) => d.data.node)
      .map((d) => {
        const n = d.data.node!;
        const col = Array.from(
          String(values[n.id] ?? n.domain_id ?? n.id),
        ).reduce((a, c) => a + c.charCodeAt(0), 0);
        return {
          node: n,
          x: d.x0 + 24 - w / 2,
          y: d.y0 + 30 - h / 2,
          w: d.x1 - d.x0,
          h: d.y1 - d.y0,
          color:
            typeof values[n.id] === "number"
              ? colors[
                  Math.min(4, Math.ceil(Math.log2(1 + Number(values[n.id]))))
                ]
              : colors[col % colors.length],
        };
      });
  }, [data, w, h, values]);
  const pos = new Map(
    cells.map((c) => [c.node.id, [c.x + c.w / 2, c.y + c.h / 2]]),
  );
  const roads = data.edges.flatMap((e) => {
    const a = pos.get(e.src),
      b = pos.get(e.dst);
    return a && b
      ? [{ e, path: [a, [(a[0] + b[0]) / 2 + 7, (a[1] + b[1]) / 2 - 7], b] }]
      : [];
  });
  const layers = [
    new PolygonLayer<Cell>({
      id: "territories",
      extruded: skyline,
      getElevation: (c) =>
        skyline
          ? Math.max(3, Math.sqrt(c.node.metrics?.complexity ?? 0) * 12)
          : 0,
      data: cells,
      getPolygon: (c) => [
        [c.x, c.y],
        [c.x + c.w, c.y],
        [c.x + c.w, c.y + c.h],
        [c.x, c.y + c.h],
      ],
      getFillColor: (c) => [c.color[0], c.color[1], c.color[2], 210],
      getLineColor: (c) =>
        c.node.id === selected || highlighted.includes(c.node.id)
          ? [226, 252, 149]
          : [135, 164, 155],
      getLineWidth: (c) =>
        c.node.id === selected || highlighted.includes(c.node.id) ? 3 : 1,
      lineWidthUnits: "pixels",
      updateTriggers: {
        getLineColor: [selected, highlighted],
        getLineWidth: [selected, highlighted],
      },
      pickable: true,
      onClick: ({ object }) => {
        if (object) onSelect(object.node);
      },
    }),
    new PathLayer({
      id: "roads",
      data: roads,
      getPath: (r) => r.path as [number, number][],
      getColor: [205, 226, 194, 125],
      getWidth: (r) => Math.min(5, 1 + Math.log(r.e.weight ?? 1)),
      widthUnits: "pixels",
      pickable: true,
    }),
    new TextLayer<Cell>({
      id: "names",
      data: cells.filter((c) => c.h > 21 && c.w > 40),
      getPosition: (c) => [c.x + c.w / 2, c.y + c.h / 2],
      getText: (c) => {
        const name = (c.node.is_entry_point ? "◆ " : "") + c.node.name;
        const cap = Math.max(3, Math.floor(c.w / 8) - 1);
        return name.length > cap ? name.slice(0, cap - 1) + "…" : name;
      },
      getSize: 12,
      getColor: [240, 251, 235],
      fontFamily: "system-ui",
      background: true,
      getBackgroundColor: [21, 38, 37, 210],
      backgroundPadding: [4, 2, 4, 2],
    }),
  ];
  return (
    <div
      className="map"
      ref={ref}
      onWheel={(e) =>
        onLevel(Math.max(0, Math.min(3, level + Math.sign(-e.deltaY))))
      }
    >
      <DeckGL
        key={String(skyline)}
        views={
          skyline
            ? new OrbitView({ id: "skyline", orbitAxis: "Z" })
            : new OrthographicView({ id: "atlas" })
        }
        initialViewState={{
          target: [0, 0, 0],
          zoom: 0,
          rotationX: skyline ? 45 : 0,
          rotationOrbit: skyline ? 18 : 0,
          minZoom: -1,
          maxZoom: 4,
        }}
        controller={{ scrollZoom: false }}
        layers={layers}
        getTooltip={({ object }) =>
          object?.node?.qualname ??
          (object?.e
            ? object.e.kind + " · " + object.e.evidence?.[0]?.snippet
            : null)
        }
      />
      <div className="maptools">
        <button onClick={() => sky(!skyline)}>
          {skyline ? "Atlas 2D" : "Skyline 3D"}
        </button>
        <button disabled={!level} onClick={() => onLevel(level - 1)}>
          −
        </button>
        <span>{["Continents", "Countries", "Cities", "Streets"][level]}</span>
        <button disabled={level === 3} onClick={() => onLevel(level + 1)}>
          +
        </button>
      </div>
    </div>
  );
}
