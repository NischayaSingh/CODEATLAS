import React from "react";
import DeckGL from "@deck.gl/react";
import { OrbitView, OrthographicView } from "@deck.gl/core";
import { PolygonLayer, PathLayer, TextLayer, LineLayer } from "@deck.gl/layers";
import LayoutWorker from "./layout.worker?worker";
import { PathStyleExtension } from "@deck.gl/extensions";
import { ScatterplotLayer } from "@deck.gl/layers";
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
  onFlow,
  impactMode = false,
}: {
  data: Atlas;
  selected: string;
  highlighted: string[];
  values: Record<string, string | number>;
  onSelect: (n: Node) => void;
  level: number;
  onFlow?: (n: Node) => void;
  impactMode?: boolean;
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
  const [tiles, setTiles] = React.useState<
    { id: string; x: number; y: number; w: number; h: number }[]
  >([]);
  const [showLow, setLow] = React.useState(true);
  const lastClick = React.useRef({ id: "", time: 0 });
  const lookup = React.useMemo(
    () => new Map(data.nodes.map((n) => [n.id, n])),
    [data.nodes],
  );
  React.useEffect(() => {
    const worker = new LayoutWorker();
    worker.onmessage = (e) => setTiles(e.data);
    worker.postMessage({
      width: w,
      height: h,
      tiles: data.nodes.map((n) => ({
        id: n.id,
        group: n.domain_id || n.id,
        weight: n.metrics?.sloc ?? 1,
      })),
    });
    return () => worker.terminate();
  }, [data.nodes, w, h]);
  const cells = React.useMemo(
    () =>
      tiles.flatMap((t) => {
        const n = lookup.get(t.id);
        if (!n) return [];
        const value = values[n.id] ?? n.domain_id ?? n.id;
        const c =
          typeof value === "number"
            ? Math.min(4, Math.ceil(Math.log2(1 + value)))
            : Array.from(value).reduce((sum, ch) => sum + ch.charCodeAt(0), 0) %
              colors.length;
        return [{ ...t, node: n, color: colors[c] }];
      }),
    [tiles, lookup, values],
  );
  const lit = React.useMemo(() => new Set(highlighted), [highlighted]);
  const dense = data.edges.length > 3000;
  const pos = React.useMemo(
    () =>
      new Map(
        cells.map((c) => [
          c.node.id,
          [c.x + c.w / 2, c.y + c.h / 2] as [number, number],
        ]),
      ),
    [cells],
  );
  const roads = React.useMemo(
    () =>
      data.edges.flatMap((e) => {
        const a = pos.get(e.src),
          b = pos.get(e.dst);
        if (!a || !b || (!showLow && e.confidence < 0.7)) return [];
        const path = dense
          ? [a, b]
          : Array.from({ length: 9 }, (_, i) => {
              const t = i / 8;
              return [
                a[0] + (b[0] - a[0]) * t + 22 * t * (1 - t),
                a[1] + (b[1] - a[1]) * t - 32 * t * (1 - t),
              ] as [number, number];
            });
        return [{ e, path }];
      }),
    [data.edges, pos, showLow, dense],
  );
  const layers = [
    new PolygonLayer<Cell>({
      id: "territories",
      extruded: skyline,
      stroked: !dense,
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
      getFillColor: (c) => [
        c.color[0],
        c.color[1],
        c.color[2],
        lit.size && !lit.has(c.node.id) ? 90 : 220,
      ],
      getLineColor: (c) =>
        c.node.id === selected || lit.has(c.node.id)
          ? [226, 252, 149]
          : [135, 164, 155],
      getLineWidth: (c) =>
        c.node.id === selected || lit.has(c.node.id) ? 3 : 1,
      lineWidthUnits: "pixels",
      updateTriggers: {
        getFillColor: [highlighted],
        getLineColor: [selected, highlighted],
        getLineWidth: [selected, highlighted],
      },
      pickable: true,
      onClick: ({ object }) => {
        if (object) {
          onSelect(object.node);
          const now = performance.now();
          if (
            now - lastClick.current.time < 400 &&
            lastClick.current.id === object.node.id
          ) {
            if (["function", "method", "paragraph"].includes(object.node.kind))
              onFlow?.(object.node);
            else onLevel(Math.min(3, level + 1));
          }
          lastClick.current = { time: now, id: object.node.id };
        }
      },
    }),
    dense
      ? new LineLayer({
          id: "dense-roads",
          data: roads,
          getSourcePosition: (r) => r.path[0],
          getTargetPosition: (r) => r.path[1],
          getColor: (r) =>
            r.e.src === selected || r.e.dst === selected
              ? [234, 248, 143, 255]
              : [174, 208, 209, 15],
          getWidth: 1,
          updateTriggers: { getColor: selected },
          pickable: true,
        })
      : new PathLayer({
          id: "roads",
          data: roads,
          getPath: (r) => r.path as [number, number][],
          getColor: (r) =>
            lit.has(r.e.src) && lit.has(r.e.dst)
              ? [234, 248, 143, 255]
              : r.e.kind === "WRITES" || r.e.kind === "READS"
                ? [242, 195, 125, 140]
                : [150, 203, 215, 135],
          extensions: [new PathStyleExtension({ dash: true })],
          getDashArray: (r: { e: { confidence: number } }) =>
            r.e.confidence < 0.7 ? [4, 3] : [0, 0],
          updateTriggers: { getColor: [highlighted] },
          getWidth: (r) => Math.min(5, 1 + Math.log(r.e.weight ?? 1)),
          widthUnits: "pixels",
          pickable: true,
        }),
    new ScatterplotLayer({
      id: "closure-rings",
      data: impactMode && pos.has(highlighted[0]) ? [1, 2, 3] : [],
      getPosition: () => pos.get(highlighted[0]) as [number, number],
      getRadius: (i) => i * 22,
      filled: false,
      stroked: true,
      getLineColor: [244, 171, 105],
      getLineWidth: 2,
      lineWidthUnits: "pixels",
      radiusUnits: "pixels",
    }),
    new TextLayer<Cell>({
      id: "names",
      data: cells.filter((c) => c.h > 21 && c.w > 40),
      getPosition: (c) => [c.x + c.w / 2, c.y + c.h / 2],
      getText: (c) => {
        const name =
          (c.node.is_entry_point
            ? "◆ "
            : ["table", "datafile"].includes(c.node.kind)
              ? "▤ "
              : "") + c.node.name;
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
        useDevicePixels={!dense}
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
            ? object.e.kind +
              " ×" +
              object.e.weight +
              " · " +
              Math.round(object.e.confidence * 100) +
              "% · " +
              object.e.evidence?.[0]?.path +
              ":" +
              object.e.evidence?.[0]?.line +
              " · " +
              object.e.evidence?.[0]?.snippet
            : null)
        }
      />
      <div className="maplegend">
        ◆ Landmark　▤ Data port　
        <button onClick={() => setLow(!showLow)}>
          {showLow ? "Hide" : "Show"} uncertain roads
        </button>
      </div>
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
