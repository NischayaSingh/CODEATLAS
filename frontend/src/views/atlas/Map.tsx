import { AtlasGroup } from "./AtlasGroup";
import { AnswerText } from "../../components/AnswerText";
import { createPortal } from "react-dom";
import { motion } from "framer-motion";
import {
  skylineCamera,
  heightScale,
  overlayDepth,
  arcPoint,
  roofLabels,
  type Point3,
} from "./Skyline";
import { fitTerritories, observeCanvasSize } from "./atlasViewport";
import { Camera } from "./Camera";
import React from "react";
import type { PeekController } from "../../components/NodePeek";
import DeckGL, { type DeckGLRef } from "@deck.gl/react";
import {
  LinearInterpolator,
  type OrbitViewState,
  OrbitViewport,
  OrbitView,
  OrthographicView,
} from "@deck.gl/core";
import { PolygonLayer, PathLayer, TextLayer, ArcLayer } from "@deck.gl/layers";
import { indexRectangles, selectionRectangle } from "./atlasLayout";
import { mapNames } from "./names";
import { edgeGeometry, edgeEndpoint } from "./atlasEdges";
import LayoutWorker from "./layout.worker?worker";
import {
  type CollisionFilterExtensionProps,
  CollisionFilterExtension,
  PathStyleExtension,
} from "@deck.gl/extensions";
import { ScatterplotLayer } from "@deck.gl/layers";
import type { Atlas, Node } from "../../lib/client";

import {
  glyph,
  AtlasBreadcrumb,
  iconImages,
  MiniMap,
  territoryColor,
  type Cell,
} from "./AtlasVisuals";
import "./atlas.css";
function observeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.body, {
    attributes: true,
    attributeFilter: ["class"],
  });
  return () => observer.disconnect();
}
const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
function observeMotion(notify: () => void) {
  preference.addEventListener("change", notify);
  return () => preference.removeEventListener("change", notify);
}

const rings = [1, 2, 3];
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
  changed,
  routeMode = false,
  repo,
  follow,
  traffic,
  onClear,
  toolbar,
  answerNodes,
  selectCitation,
  followUp,
  peek,
}: {
  onClear: () => void;
  answerNodes?: Atlas;
  selectCitation?: (id: string) => void;
  followUp?: (summary: string) => void;
  peek?: PeekController;
  data: Atlas;
  selected: string;
  highlighted: string[];
  values: Record<string, string | number>;
  onSelect: (n: Node) => void;
  level: number;
  onFlow?: (n: Node) => void;
  impactMode?: boolean;
  changed?: string[];
  routeMode?: boolean;
  repo?: string;
  follow?: (level: number, id: string) => void;
  toolbar?: HTMLElement | null;
  traffic?: Atlas["edges"];
  onLevel: (l: number) => void;
}) {
  const reduced = React.useSyncExternalStore(
    observeMotion,
    () => preference.matches,
  );
  const light = React.useSyncExternalStore(observeTheme, () =>
    document.body.classList.contains("light"),
  );
  const [flatCamera, setFlatCamera] = React.useState({ scale: 1, x: 0, y: 0 });
  const { scale: mapScale, x: panX, y: panY } = flatCamera;
  const [skyline, sky] = React.useState(false);
  const deckRef = React.useRef<DeckGLRef<OrbitView | OrthographicView>>(null);
  const ref = React.useRef<HTMLDivElement>(null);
  const [size, resize] = React.useState([0, 0]);
  const [pitch, setPitch] = React.useState(55);
  const [orbit, setOrbit] = React.useState<OrbitViewState>();
  const [reset, resetView] = React.useReducer((n) => n + 1, 0);
  React.useLayoutEffect(() => observeCanvasSize(ref.current!, resize), []);
  const [w, h] = size;
  // Drawer resizes only refit the cached tiles inside the available viewport.
  const [layoutSize, setLayoutSize] = React.useState<number[]>([]);
  React.useLayoutEffect(() => {
    const area = ref.current?.closest<HTMLElement>(".work-area");
    if (area) return observeCanvasSize(area, setLayoutSize);
  }, []);
  const [layoutWidth = w, layoutHeight = h] = layoutSize;
  const [tiles, setTiles] = React.useState<
    {
      id: string;
      x: number;
      y: number;
      w: number;
      h: number;
      more: number;
      members: string[];
    }[]
  >([]);
  const [showLow, setLow] = React.useState(true);
  const pinchDistance = React.useRef(0);
  const lastClick = React.useRef({ id: "", time: 0 });
  const lookup = React.useMemo(
    () => new Map(data.nodes.map((n) => [n.id, n])),
    [data.nodes],
  );
  const aliases = React.useMemo(() => {
    const packages = new Map<string, Node[]>();
    for (const n of data.nodes)
      if (n.kind === "package" || n.kind === "module") {
        const siblings = packages.get(n.parent_id) ?? [];
        siblings.push(n);
        packages.set(n.parent_id, siblings);
      }
    const result = new Map<string, string>();
    for (const [id, group] of packages) {
      const domain = lookup.get(id);
      if (
        domain?.kind === "domain" &&
        group.length === 1 &&
        group[0].name.split("/").pop() === domain.name
      )
        result.set(domain.id, group[0].id);
    }
    return result;
  }, [lookup, data.nodes]);
  const hierarchy = React.useMemo(() => {
    const nodes = answerNodes?.nodes ?? data.nodes;
    const byId = new Map(nodes.map((n) => [n.id, n]));
    type Stats = {
      files: number;
      functions: number;
      entries: string[];
      children: Node[];
    };
    const stats = new Map<string, Stats>();
    for (const n of nodes) {
      let parent = n.parent_id;
      const seen = new Set<string>();
      while (parent && !seen.has(parent)) {
        seen.add(parent);
        const info = stats.get(parent) ?? {
          files: 0,
          functions: 0,
          entries: [],
          children: [],
        };
        if (parent === n.parent_id) info.children.push(n);
        if (n.kind === "file") info.files++;
        if (["function", "method", "paragraph"].includes(n.kind))
          info.functions++;
        if (n.is_entry_point && info.entries.length < 3)
          info.entries.push(n.name);
        stats.set(parent, info);
        parent = byId.get(parent)?.parent_id ?? "";
      }
    }
    for (const info of stats.values()) {
      info.children.sort(
        (a, b) =>
          (a.domain_id ?? "").localeCompare(b.domain_id ?? "") ||
          a.path.localeCompare(b.path) ||
          a.name.localeCompare(b.name) ||
          a.id.localeCompare(b.id),
      );
    }
    return stats;
  }, [answerNodes, data.nodes]);
  const names = React.useMemo(
    () => mapNames(answerNodes?.nodes ?? data.nodes),
    [answerNodes, data.nodes],
  );
  const called = (n: Node) => names.get(n.id) ?? n.name;
  const populated = (n: Node) =>
    !["domain", "package"].includes(n.kind) ||
    !!hierarchy.get(n.id)?.files ||
    !!hierarchy.get(n.id)?.functions ||
    !!hierarchy.get(n.id)?.entries.length;
  const everything = React.useMemo(
    () => new Map((answerNodes?.nodes ?? data.nodes).map((n) => [n.id, n])),
    [answerNodes, data.nodes],
  );
  /** What stands on the map for a piece of code: itself, or what it is part of. Only
   *  the outermost gets a tile, and shows what is inside it. */
  const tileOf = React.useCallback(
    (id: string) => {
      let found = "";
      const seen = new Set<string>();
      while (id && !seen.has(id)) {
        seen.add(id);
        if (lookup.has(id) && !aliases.has(id)) found = id;
        id = everything.get(id)?.parent_id ?? "";
      }
      return found;
    },
    [everything, lookup, aliases],
  );
  // The tile of a selection that did not make it among those with room of their own.
  const [must, setMust] = React.useState("");
  React.useEffect(() => {
    const tile = selected && tileOf(selected);
    if (tile && tiles.some((t) => t.members.includes(tile))) setMust(tile);
  }, [selected, tiles, tileOf]);
  React.useEffect(() => {
    if (!layoutWidth || !layoutHeight) return;
    const worker = new LayoutWorker();
    worker.onmessage = (e) => setTiles(e.data);
    worker.postMessage({
      width: layoutWidth,
      height: layoutHeight,
      tiles: data.nodes
        .filter(
          (n) => !aliases.has(n.id) && populated(n) && tileOf(n.id) === n.id,
        )
        .map((n) => ({
          id: n.id,
          name: n.name,
          path: n.path,
          group: n.domain_id || n.id,
          weight: n.metrics?.sloc ?? 1,
          // Room goes to the largest first, to tests last, and always to the selection.
          rank:
            n.id === must
              ? Infinity
              : (1 + (n.metrics?.sloc ?? 0) + 10 * (n.metrics?.fan_in ?? 0)) *
                (n.layer === "test" ? 0.01 : 1),
          container: !!hierarchy.get(n.id)?.children.length,
        })),
    });
    return () => worker.terminate();
  }, [
    data.nodes,
    aliases,
    layoutWidth,
    layoutHeight,
    hierarchy,
    level,
    tileOf,
    must,
  ]);
  const fittedTiles = React.useMemo(
    () => fitTerritories(tiles, w, h),
    [tiles, w, h],
  );
  const rectangles = React.useMemo(
    () => indexRectangles(fittedTiles, aliases),
    [fittedTiles, aliases],
  );
  const territories = React.useMemo(() => {
    const key = (n: Node) => values[n.id] ?? n.domain_id ?? n.id;
    const categories = [
      ...new Set(
        data.nodes.map(key).filter((v): v is string => typeof v === "string"),
      ),
    ].sort();
    const indices = new Map(categories.map((k, i) => [k, i]));
    return fittedTiles.flatMap((t) => {
      const node = lookup.get(t.id);
      if (!node) return [];
      const k = key(node);
      const index =
        typeof k === "number"
          ? Math.min(7, Math.ceil(Math.log2(1 + Math.max(0, k))))
          : (indices.get(k) ?? 0);
      const hatched =
        node.is_dead ||
        node.layer === "test" ||
        node.kind === "test" ||
        /(?:^|\/)(?:tests?|__tests__)(?:\/|$)|(?:^|\/)test_[^/]+|_test\.|\.(?:spec|test)\./i.test(
          node.path,
        );
      return [
        {
          ...t,
          node,
          hatched,
          color: hatched ? [133, 145, 163] : territoryColor(index),
        },
      ];
    });
  }, [data.nodes, fittedTiles, lookup, values]);
  const cells = territories;
  const extent = React.useMemo(
    () =>
      cells.reduce(
        (v, c) => [
          Math.max(v[0], 2 * Math.abs(c.x), 2 * Math.abs(c.x + c.w)),
          Math.max(v[1], 2 * Math.abs(c.y), 2 * Math.abs(c.y + c.h)),
        ],
        [0, 0],
      ),
    [cells],
  );
  const roof = React.useMemo(() => heightScale(cells, extent), [cells, extent]);
  const [notice, setNotice] = React.useState("");
  const fallback = () => {
    sky(false);
    setNotice("Skyline is unavailable. Showing Atlas 2D.");
  };
  const hatches = React.useMemo(
    () =>
      cells.flatMap((c) => {
        if (!c.hatched) return [];
        const z = skyline ? roof(c.node.metrics?.complexity) + 0.5 : 0;
        const lines: number[][][] = [];
        for (let offset = 4; offset < c.w + c.h; offset += 8) {
          const left = Math.max(0, offset - c.h),
            right = Math.min(c.w, offset);
          lines.push([
            [c.x + left, c.y + offset - left, z],
            [c.x + right, c.y + offset - right, z],
          ]);
        }
        return lines;
      }),
    [cells, skyline],
  );

  const [hover, setHover] = React.useState("");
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
  const [explanation, setExplanation] = React.useState<string[]>();
  const pending = React.useRef<AbortController>();
  React.useEffect(() => {
    setExplanation(undefined);
    return () => pending.current?.abort();
  }, [repo, selected, level, skyline]);
  async function explainView() {
    const deck = deckRef.current?.deck;
    const viewport = deck?.getViewports()[0];
    const canvas = deck?.getCanvas()?.getBoundingClientRect();
    const clip = ref.current?.getBoundingClientRect();
    if (!repo || !viewport || !canvas || !clip) return;
    const domains = new Set<string>();
    for (const c of cells) {
      const z = skyline ? roof(c.node.metrics?.complexity) : 0;
      const corners = [
        [0, 0],
        [c.w, 0],
        [0, c.h],
        [c.w, c.h],
      ].map(([dx, dy]) => {
        const [x, y] = viewport.project([c.x + dx, c.y + dy, z]);
        return [
          canvas.left + (x * canvas.width) / viewport.width,
          canvas.top + (y * canvas.height) / viewport.height,
        ];
      });
      if (
        corners.every((p) => p[0] < clip.left) ||
        corners.every((p) => p[0] > clip.right) ||
        corners.every((p) => p[1] < clip.top) ||
        corners.every((p) => p[1] > clip.bottom)
      )
        continue;
      const domain = c.node.kind === "domain" ? c.node.id : c.node.domain_id;
      if (domain) domains.add(domain);
    }
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setExplanation(["Reading this view…"]);
    try {
      const response = await fetch("/api/ai/ask", {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          repo,
          question: "Explain this view",
          selection: selected,
          view: {
            mode: skyline ? "Explore · Skyline" : "Explore · Atlas",
            level,
            domains: [...domains],
          },
        }),
      });
      if (!response.ok) throw Error();
      const result = await response.json();
      if (!controller.signal.aborted)
        setExplanation(result.answer_md.split("\n").slice(0, 3));
    } catch {
      if (!controller.signal.aborted)
        setExplanation(["This view could not be explained. Try again."]);
    }
  }
  const [breadcrumb, setBreadcrumb] = React.useState<{
    id: string;
    selection: string;
  }>();
  const cameraId =
    selected && breadcrumb?.selection === selected ? breadcrumb.id : selected;
  const allNodes = everything;
  // The selection and all it is part of.
  const above = React.useMemo(() => {
    const found = new Set<string>();
    let id = selected;
    while (id && !found.has(id)) {
      found.add(id);
      id = everything.get(id)?.parent_id ?? "";
    }
    return found;
  }, [selected, everything]);
  /** How much is inside, without counting what cannot be there. */
  const counts = (n: Node) => {
    const info = hierarchy.get(n.id);
    const said = (count: number, one: string) =>
      count
        ? [count.toLocaleString("en") + " " + one + (count > 1 ? "s" : "")]
        : [];
    const found = [
      ...said(info?.files ?? 0, "file"),
      ...said(info?.functions ?? 0, "function"),
    ];
    return found.join(" · ") || n.kind.replace(/_/g, " ");
  };
  const edges = React.useMemo(() => {
    const all =
      level === 3 && traffic ? [...data.edges, ...traffic] : data.edges;
    return showLow ? all : all.filter((e) => e.confidence >= 0.7);
  }, [data.edges, traffic, level, showLow]);
  const roads = React.useMemo(
    () =>
      edgeGeometry(
        edges,
        rectangles,
        allNodes,
        level,
        selected,
        hover,
        mapScale,
      ),
    [edges, rectangles, allNodes, level, selected, hover, mapScale],
  );
  const owner = (id: string) =>
    edgeEndpoint(id, level, rectangles, allNodes)?.id;
  const selectedNode = allNodes.get(selected);
  const selectedCell = selectionRectangle(cameraId, rectangles, allNodes);
  const highlightedCell = selectionRectangle(selected, rectangles, allNodes);
  const clearSelection = () => {
    setBreadcrumb(undefined);
    onClear();
  };
  React.useEffect(() => {
    if (!selected) return;
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !document.querySelector("dialog[open]"))
        clearSelection();
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [selected, onClear]);
  const center: [number, number] | undefined = selectedCell
    ? [selectedCell.x + selectedCell.w / 2, selectedCell.y + selectedCell.h / 2]
    : undefined;
  const tallest = React.useMemo(
    () =>
      cells.reduce((v, c) => Math.max(v, roof(c.node.metrics?.complexity)), 0),
    [cells],
  );
  const fitted = React.useMemo(
    () => skylineCamera(w, h, extent, tallest, pitch),
    [w, h, extent[0], extent[1], tallest, pitch],
  );
  React.useLayoutEffect(() => {
    setOrbit(undefined);
  }, [fitted, repo, skyline]);
  const camera = orbit ?? fitted;
  const projection = React.useMemo(
    () =>
      new OrbitViewport({
        ...camera,
        width: Math.max(1, w),
        height: Math.max(1, h),
        orthographic: true,
      }),
    [camera, w, h],
  );
  const captions = React.useMemo(
    () =>
      skyline ? roofLabels(cells, projection, roof, selected, fitted.zoom) : [],
    [skyline, cells, projection, roof, selected, fitted.zoom],
  );
  const arcs = React.useMemo(
    () =>
      skyline
        ? roads.map((r) => {
            const source = lookup.get(r.e.src)!,
              target = lookup.get(r.e.dst)!;
            const a: Point3 = [
              ...r.path[0],
              roof(source.metrics?.complexity) + 1,
            ];
            const b: Point3 = [
              ...r.path[r.path.length - 1],
              roof(target.metrics?.complexity) + 1,
            ];
            return { r, source, target, a, b, height: 0.3 };
          })
        : [],
    [skyline, roads, lookup, roof],
  );
  const near = new Set([selected]);
  for (const { r, source, target } of arcs)
    if ([r.e.src, r.e.dst].includes(owner(selected) ?? "")) {
      near.add(source.id);
      near.add(target.id);
    }
  const viewState = {
    target: [-panX / mapScale, -panY / mapScale, 0] as Point3,
    zoom: Math.log2(mapScale),
  };
  const route = React.useMemo(() => {
    if (!routeMode || highlighted.length < 2) return "";
    const points = highlighted.map((id) => pos.get(id));
    if (points.some((point) => !point)) return "";
    return "M" + points.map((point) => point!.join(" ")).join(" L");
  }, [routeMode, highlighted, pos]);
  const focus = React.useMemo(() => {
    if (!hover || !lookup.has(hover)) return null;
    const ids = new Set([hover]);
    for (const { e } of roads)
      if (e.src === hover || e.dst === hover) {
        ids.add(e.src);
        ids.add(e.dst);
      }
    return ids;
  }, [hover, lookup, roads]);
  // How the other tiles are tied to the one in question. It stands in their headings:
  // numbers on the lines would lie on top of the names.
  const ties = React.useMemo(() => {
    const at = owner(selected) || owner(hover);
    const found = new Map<string, { used: number; uses: number }>();
    if (!at) return found;
    for (const { e } of roads) {
      if (e.src === e.dst || (e.src !== at && e.dst !== at)) continue;
      const other = e.src === at ? e.dst : e.src;
      const tie = found.get(other) ?? { used: 0, uses: 0 };
      tie[e.src === at ? "used" : "uses"] += e.weight;
      found.set(other, tie);
    }
    return found;
  }, [roads, selected, hover, rectangles, allNodes]);
  const tied = (id: string) => {
    const tie = ties.get(id);
    if (!tie) return null;
    const said = [
      tie.used && "used " + tie.used + "×",
      tie.uses && "uses it " + tie.uses + "×",
    ].filter(Boolean);
    return <em className="territory-tie">{said.join(" · ")}</em>;
  };
  const faded = (id: string) =>
    focus ? !focus.has(id) : lit.size > 0 && !lit.has(id);
  const activeEdge = (e: { src: string; dst: string }) =>
    [e.src, e.dst].some(
      (id) => id === owner(selected) || (!selected && id === owner(hover)),
    );
  const roadColor = (
    r: (typeof roads)[number],
  ): [number, number, number, number] =>
    activeEdge(r.e) ? [154, 116, 52, 255] : [138, 133, 119, selected ? 64 : 89];
  const zones = React.useMemo(
    () => new Set(impactMode ? changed : []),
    [impactMode, changed],
  );
  const arcColor = roadColor;
  const layers = [
    new PolygonLayer<Cell>({
      id: "territories",
      extruded: skyline,
      parameters: skyline
        ? { depthCompare: "less-equal", depthWriteEnabled: true }
        : {},
      stroked: !skyline,
      getElevation: (c) => (skyline ? roof(c.node.metrics?.complexity) : 0),
      data: cells,
      getPolygon: (c) => [
        [c.x, c.y],
        [c.x + c.w, c.y],
        [c.x + c.w, c.y + c.h],
        [c.x, c.y + c.h],
      ],
      getFillColor: (c) =>
        skyline
          ? [
              Math.round(c.color[0] * 0.55),
              Math.round(c.color[1] * 0.55),
              Math.round(c.color[2] * 0.55),
              selected && !near.has(c.node.id) ? 204 : 255,
            ]
          : zones.has(c.node.id)
            ? [176, 133, 47, 94]
            : [
                c.color[0],
                c.color[1],
                c.color[2],
                faded(c.node.id) ? (selected ? 62 : 24) : 77,
              ],
      getLineColor: (c) =>
        zones.has(c.node.id)
          ? [176, 133, 47, 255]
          : c.node.id === selected
            ? [154, 116, 52, 255]
            : [
                Math.min(255, c.color[0] + 18),
                Math.min(255, c.color[1] + 18),
                Math.min(255, c.color[2] + 18),
                faded(c.node.id) && !selected ? 70 : 255,
              ],
      getLineWidth: (c) => (zones.has(c.node.id) ? 3 : 1),
      lineWidthUnits: "pixels",
      updateTriggers: {
        getFillColor: [highlighted, focus, zones, selected, skyline, arcs],
        getLineColor: [selected, highlighted, focus, zones],
        getLineWidth: [zones],
      },
      pickable: true,
      onClick: ({ object }, event) => {
        if (object && !("more" in object && object.more) && object.node.id) {
          const mouse = event.srcEvent as MouseEvent;
          if (mouse.button === 2) return;
          peek?.close();
          onSelect(object.node);
          const now = performance.now();
          if (
            now - lastClick.current.time < 400 &&
            lastClick.current.id === object.node.id
          ) {
            if (["function", "method", "paragraph"].includes(object.node.kind))
              onFlow?.(object.node);
          }
          lastClick.current = { time: now, id: object.node.id };
        }
      },
    }),
    new PolygonLayer<Cell>({
      id: "skyline-caps",
      visible: skyline,
      data: cells,
      stroked: false,
      material: false,
      pickable: false,
      getPolygon: (c) =>
        [
          [c.x, c.y],
          [c.x + c.w, c.y],
          [c.x + c.w, c.y + c.h],
          [c.x, c.y + c.h],
        ].map(([x, y]) => [x, y, roof(c.node.metrics?.complexity) + 0.05]),
      getFillColor: (c) =>
        selected === c.node.id
          ? [176, 133, 47, 255]
          : [
              Math.min(255, c.color[0] + 25),
              Math.min(255, c.color[1] + 25),
              Math.min(255, c.color[2] + 25),
              selected && !near.has(c.node.id) ? 204 : 255,
            ],
      updateTriggers: { getPolygon: roof, getFillColor: [selected, arcs] },
    }),
    new PathLayer({
      id: "test-unused-hatching",
      visible: !skyline,
      data: hatches,
      getPath: (path) => path as [number, number, number][],
      getColor: [136, 148, 166, 110],
      getWidth: 1,
      widthUnits: "pixels",
    }),
    new PathLayer({
      id: "roads",
      visible: !skyline,
      data: roads,
      getPath: (r) => r.path,
      getColor: roadColor,
      getWidth: (r) => Math.min(3, 1.5 + Math.log1p(r.e.weight) * 0.5),
      widthMinPixels: 1.5,
      widthUnits: "pixels",
      extensions: [new PathStyleExtension({ dash: true })],
      getDashArray: (r: (typeof roads)[number]) =>
        r.e.confidence < 0.7 ? [4, 3] : [0, 0],
      updateTriggers: { getColor: [hover, selected, zones, lit, impactMode] },
      pickable: true,
    }),
    new PathLayer({
      id: "arrows",
      visible: !skyline,
      data: roads,
      getPath: (r) => r.arrow,
      getColor: roadColor,
      getWidth: (r) => Math.min(3, 1.5 + Math.log1p(r.e.weight) * 0.5),
      widthUnits: "pixels",
      updateTriggers: { getColor: [hover, selected, zones, lit, impactMode] },
    }),
    new ScatterplotLayer({
      id: "closure-rings-" + highlighted[0],
      data: impactMode && pos.has(highlighted[0]) ? rings : [],
      getPosition: () => pos.get(highlighted[0]) as [number, number],
      getRadius: (i) => i * 22,
      filled: false,
      stroked: true,
      getLineColor: (i) =>
        i === 1 ? [140, 47, 57] : i === 2 ? [168, 90, 60] : [176, 133, 47],
      transitions: reduced
        ? {}
        : { getRadius: { duration: 360, enter: () => [0] } },
      updateTriggers: { getPosition: [pos, highlighted[0]] },
      getLineWidth: 2,
      lineWidthUnits: "pixels",
      radiusUnits: "pixels",
    }),
    new ArcLayer({
      id: "skyline-roof-arcs",
      data: arcs,
      parameters: overlayDepth,
      getSourcePosition: (d) => d.a,
      getTargetPosition: (d) => d.b,
      getHeight: (d) => d.height,
      getWidth: (d) => Math.min(3, 1.5 + Math.log1p(d.r.e.weight) * 0.5),
      widthUnits: "pixels",
      getSourceColor: (d) => arcColor(d.r),
      getTargetColor: (d) => arcColor(d.r),
      updateTriggers: {
        getSourceColor: [hover, selected, lit, zones, impactMode],
        getTargetColor: [hover, selected, lit, zones, impactMode],
      },
    }),
    new TextLayer({
      id: "skyline-arrowheads",
      data: arcs,
      parameters: overlayDepth,
      billboard: true,
      getText: () => "➤",
      getSize: 14,
      getColor: (d) => arcColor(d.r),
      getPosition: (d) => arcPoint(d.a, d.b, 0.99, d.height),
      getAngle: (d) => {
        const a = projection.project(arcPoint(d.a, d.b, 0.98, d.height));
        const b = projection.project(arcPoint(d.a, d.b, 1, d.height));
        return (Math.atan2(a[1] - b[1], b[0] - a[0]) * 180) / Math.PI;
      },
      updateTriggers: {
        getAngle: projection,
        getColor: [hover, selected, lit, zones, impactMode],
      },
    }),
  ];
  const breadcrumbNav = (
    <AtlasBreadcrumb
      repo={repo}
      selected={selected}
      lookup={lookup}
      onSelect={(n) => setBreadcrumb({ id: n.id, selection: selected })}
    />
  );
  const mapTools = (
    <>
      <details className="atlas-key">
        <summary title="Legend" aria-label="Legend">
          ☷
        </summary>
        <div>
          {Object.entries(iconImages).map(([kind, image]) => (
            <span key={kind}>
              <img src={image.url} alt="" />
              {
                {
                  endpoint: "Endpoint",
                  database: "Database / table",
                  cloud: "External API",
                  pin: "Entry point",
                }[kind]
              }
            </span>
          ))}
          <span className="hatch-key">Tests / unused code</span>
          <button title="Uncertain roads" onClick={() => setLow(!showLow)}>
            {showLow ? "Hide guessed links" : "Show guessed links"}
          </button>
        </div>
      </details>
      <div className="maptools">
        <button
          aria-label={skyline ? "Atlas 2D" : "Skyline 3D"}
          title={skyline ? "Atlas 2D" : "Skyline 3D"}
          onClick={() => {
            if (
              !skyline &&
              !deckRef.current?.deck?.getCanvas()?.getContext("webgl2")
            ) {
              fallback();
              return;
            }
            setNotice("");
            setPitch(55);
            setOrbit(undefined);
            sky(!skyline);
          }}
        >
          {skyline ? "▦" : "▥"}
        </button>
        {skyline && (
          <>
            <button
              onClick={() => {
                setPitch(55);
                setOrbit(undefined);
              }}
            >
              Reset view
            </button>
            <button
              onClick={() => {
                setPitch((camera.rotationX ?? 45) > 75 ? 55 : 0);
                setOrbit(undefined);
              }}
            >
              {(camera.rotationX ?? 45) > 75 ? "Angled" : "Top-down"}
            </button>
            <details style={{ position: "relative" }}>
              <summary>Labels</summary>
              <div
                style={{
                  position: "absolute",
                  bottom: "100%",
                  right: 0,
                  zIndex: 8,
                  width: 240,
                  maxHeight: "40vh",
                  overflow: "auto",
                  background: "var(--panel)",
                  padding: 8,
                }}
              >
                {[...captions]
                  .sort((a, b) => a.number - b.number)
                  .map((d) => (
                    <button
                      key={d.c.node.id}
                      style={{
                        display: "block",
                        width: "100%",
                        textAlign: "left",
                      }}
                      onClick={(e) => {
                        e.currentTarget
                          .closest("details")
                          ?.removeAttribute("open");
                        setOrbit({
                          ...camera,
                          target: d.point,
                          zoom: Math.min(
                            4,
                            Math.max(camera.zoom, fitted.zoom + 1),
                          ),
                          transitionDuration: reduced ? 0 : 300,
                          transitionInterpolator: new LinearInterpolator([
                            "target",
                            "zoom",
                          ]),
                        });
                      }}
                    >
                      {d.number} · {d.c.node.qualname || d.c.node.name}
                    </button>
                  ))}
              </div>
            </details>
            <small title="Height rises with the square root of complexity, capped at 12% of the map span">
              Height = complexity · max 12% of span
            </small>
          </>
        )}
      </div>
    </>
  );
  return (
    <div className="atlas-frame">
      {toolbar &&
        createPortal(
          <div className="explain-anchor">
            <button aria-expanded={!!explanation} onClick={explainView}>
              Explain this view
            </button>
            {explanation && (
              <aside
                className="view-explanation"
                aria-label="View explanation"
                aria-live="polite"
              >
                <button
                  className="explain-close"
                  aria-label="Close explanation"
                  onClick={() => {
                    pending.current?.abort();
                    setExplanation(undefined);
                  }}
                >
                  ×
                </button>
                {explanation.map((line, i) => {
                  const label = line.match(
                    /^(What you're looking at:|What stands out:|Try next:)\s*/,
                  );
                  return (
                    <p key={i}>
                      {label && <strong>{label[1]} </strong>}
                      <AnswerText
                        text={line.slice(label?.[0].length ?? 0)}
                        find={(key) =>
                          lookup.get(key) ??
                          answerNodes?.nodes.find((n) => n.id === key)
                        }
                        pick={(key) => selectCitation?.(key)}
                      />
                    </p>
                  );
                })}
                {explanation.length === 3 && followUp && (
                  <button
                    className="follow-link"
                    onClick={() => {
                      followUp(explanation.join("\n"));
                      setExplanation(undefined);
                    }}
                  >
                    Ask a follow-up
                  </button>
                )}
              </aside>
            )}
          </div>,
          toolbar,
        )}
      {notice && <small role="status">{notice}</small>}
      {toolbar ? createPortal(breadcrumbNav, toolbar) : breadcrumbNav}
      <div
        onWheelCapture={() => {
          setHover("");
          peek?.close();
        }}
        onPointerMoveCapture={(e) => {
          if (e.buttons) {
            setHover("");
            peek?.close();
          }
        }}
        onMouseLeave={(e) => {
          if (
            e.relatedTarget instanceof Element &&
            e.relatedTarget.closest(".node-peek")
          )
            return;
          setHover("");
          peek?.leave();
        }}
        onContextMenu={(e) => {
          if (skyline) {
            e.preventDefault();
            return;
          }
          if (!peek) return;
          const canvas = deckRef.current?.deck?.getCanvas();
          if (!canvas) return;
          const bounds = canvas.getBoundingClientRect();
          const info = deckRef.current?.pickObject({
            x: ((e.clientX - bounds.left) * canvas.clientWidth) / bounds.width,
            y: ((e.clientY - bounds.top) * canvas.clientHeight) / bounds.height,
            layerIds: ["territories"],
          });
          if (info?.object?.node) {
            e.preventDefault();
            peek.enter(info.object.node.id, e.clientX, e.clientY, true);
          }
        }}
        onDoubleClick={(e) => {
          if (
            skyline ||
            (e.target as Element).closest("button,input,.atlas-group-list")
          )
            return;
          const canvas = deckRef.current?.deck?.getCanvas();
          if (!canvas) return;
          const r = canvas.getBoundingClientRect();
          if (
            !deckRef.current?.pickObject({
              x: ((e.clientX - r.left) * canvas.clientWidth) / r.width,
              y: ((e.clientY - r.top) * canvas.clientHeight) / r.height,
              layerIds: ["territories"],
            })?.object
          )
            onLevel(Math.max(0, level - 1));
        }}
        className="map"
        ref={ref}
      >
        <Camera
          repo={repo}
          follow={follow}
          level={level}
          selected={cameraId}
          onCamera={setFlatCamera}
          functionFit={["function", "method", "paragraph"].includes(
            selectedNode?.kind ?? "",
          )}
          onZoomOut={() => onLevel(Math.max(0, level - 1))}
          extent={extent}
          size={size}
          onRecenter={() => {
            setOrbit(undefined);
            resetView();
            if (!skyline) onLevel(0);
            peek?.close();
          }}
          center={center}
          territory={selectedCell}
          reduced={reduced}
          skyline={skyline}
          toolbar={toolbar}
        >
          <DeckGL
            ref={deckRef}
            key={String(skyline) + ":" + reset}
            width="100%"
            height="100%"
            useDevicePixels={!dense}
            views={
              skyline
                ? new OrbitView({
                    id: "skyline",
                    orbitAxis: "Z",
                    orthographic: true,
                  })
                : new OrthographicView({ id: "atlas" })
            }
            viewState={skyline ? camera : viewState}
            onViewStateChange={({ viewState: next }) => {
              if (skyline && "rotationOrbit" in next)
                setOrbit(next as OrbitViewState);
            }}
            onError={skyline ? fallback : undefined}
            controller={
              skyline
                ? { dragMode: "pan", scrollZoom: true, dragRotate: true }
                : false
            }
            onClick={(info) => {
              if (!info.object && selected) clearSelection();
            }}
            onHover={({ object }, event) => {
              const id = object?.node?.id ?? "";
              setHover(id);
              if (!id) {
                peek?.leave();
                return;
              }
              const mouse = event.srcEvent as MouseEvent;
              if (mouse.buttons || !peek || skyline) return;
              const canvas = deckRef.current?.deck
                ?.getCanvas()
                ?.getBoundingClientRect();
              const viewport = deckRef.current?.deck?.getViewports()[0];
              const clip = ref.current?.getBoundingClientRect();
              if (!canvas || !viewport || !clip) return;
              const z = skyline ? roof(object.node.metrics?.complexity) : 0;
              const xs = [
                [0, 0],
                [object.w, 0],
                [0, object.h],
                [object.w, object.h],
              ].map(
                ([dx, dy]) =>
                  canvas.left +
                  (viewport.project([object.x + dx, object.y + dy, z])[0] *
                    canvas.width) /
                    viewport.width,
              );
              peek.enter(
                id,
                Math.min(clip.right, Math.max(...xs)),
                mouse.clientY,
                false,
                Math.max(clip.left, Math.min(...xs)),
                ref.current ?? undefined,
              );
            }}
            layers={layers}
            getTooltip={({ object }) =>
              (!skyline && object?.node && !object.more
                ? {
                    text: object.node.qualname + " · " + counts(object.node),
                  }
                : null) ||
              (peek && !skyline && object?.node
                ? null
                : object?.node?.qualname) ||
              (!peek && object?.node?.name) ||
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
          {skyline && (
            <>
              <svg
                aria-hidden="true"
                width="100%"
                height="100%"
                style={{
                  position: "absolute",
                  inset: 0,
                  pointerEvents: "none",
                }}
              >
                {captions.map((d) => (
                  <line
                    key={d.c.node.id}
                    x1={d.x}
                    y1={d.y}
                    x2={d.left + d.width / 2}
                    y2={d.top + 10}
                    stroke="#cfc7b4"
                    strokeOpacity={0.7}
                  />
                ))}
              </svg>
              {captions.map((d) => (
                <span
                  data-skyline-label
                  key={d.c.node.id}
                  title={d.c.node.qualname || d.c.node.name}
                  onClick={() => onSelect(d.c.node)}
                  style={{
                    position: "absolute",
                    left: d.left,
                    top: d.top,
                    width: d.width,
                    height: 20,
                    textAlign: "center",
                    font: "12px/18px Avenir Next, system-ui, sans-serif",
                    whiteSpace: "nowrap",
                    background: "rgba(10,14,22,0.85)",
                    color: "#f3eee2",
                    border:
                      d.c.node.kind === "domain"
                        ? "1px solid #b0852f"
                        : "1px solid transparent",
                    borderRadius: 12,
                    zIndex: d.c.node.id === selected ? 4 : 2,
                  }}
                >
                  {d.label}
                </span>
              ))}
            </>
          )}
          {!skyline && (
            <div className="atlas-labels">
              {cells.map((c) => {
                const info = hierarchy.get(c.node.id);
                let children = info?.children.filter(populated) ?? [];
                const isContainer = !!children.length;
                const inside = counts(c.node);
                const columns = Math.max(
                  1,
                  Math.floor((c.w * mapScale - 12) / 96),
                );
                const slots =
                  columns * Math.max(0, Math.floor((c.h * mapScale - 44) / 30));
                const showChildren = children.length <= slots && slots > 0;
                const icon = glyph(c.node);
                const members = c.members
                  .map((id) => lookup.get(id))
                  .filter((n): n is Node => !!n);
                const choose = (n: Node) => {
                  if (n.id) onSelect(n);
                };
                const scope =
                  members.length &&
                  members.every((n) => n.domain_id === members[0].domain_id)
                    ? (answerNodes?.nodes.find(
                        (n) => n.id === members[0].domain_id,
                      )?.name ?? "this view")
                    : "this view";
                const shown = Math.max(0, slots - 1);
                // The selection must not hide behind "more".
                const at = children.findIndex((n) => above.has(n.id));
                if (at >= (showChildren ? slots : shown))
                  children = [
                    children[at],
                    ...children.slice(0, at),
                    ...children.slice(at + 1),
                  ];

                return (
                  <div
                    className="atlas-territory"
                    key={c.node.id}
                    style={{
                      left: w / 2 + panX + c.x * mapScale,
                      top: h / 2 + panY + c.y * mapScale,
                      width: c.w * mapScale,
                      height: c.h * mapScale,
                      outline:
                        c.id === highlightedCell?.id
                          ? "2px solid var(--accent)"
                          : undefined,
                      outlineOffset: -2,
                    }}
                    title={c.node.qualname + " · " + inside}
                  >
                    {c.more ? (
                      <AtlasGroup
                        items={members}
                        scope={scope}
                        inline={c.w >= 190 && c.h >= 145}
                        choose={choose}
                        called={called}
                      />
                    ) : (
                      <div
                        hidden={isContainer && !c.more && !slots}
                        className={
                          isContainer && !c.more && slots > 0
                            ? "territory-header"
                            : "territory-name"
                        }
                      >
                        {icon && (
                          <img
                            src={iconImages[icon].url}
                            width="12"
                            height="12"
                            alt=""
                          />
                        )}
                        <b>
                          {c.more && c.node.id !== selected
                            ? "+" + c.more + " more"
                            : called(c.node)}
                        </b>
                        {isContainer && !c.more && slots > 0 && (
                          <small>{inside}</small>
                        )}
                        {tied(c.node.id)}
                      </div>
                    )}
                    {isContainer &&
                      !c.more &&
                      (slots > 0 ? (
                        <div
                          className="territory-children"
                          style={{
                            gridTemplateColumns:
                              "repeat(" + columns + ",minmax(0,1fr))",
                          }}
                        >
                          {children
                            .slice(0, showChildren ? slots : shown)
                            .map((n, i) => (
                              <button
                                key={n.id}
                                style={{
                                  outline: above.has(n.id)
                                    ? "2px solid var(--accent)"
                                    : undefined,
                                  outlineOffset: -2,
                                }}
                                title={n.qualname}
                                onPointerDown={(e) => e.stopPropagation()}
                                onClick={() => {
                                  onSelect(n);
                                }}
                              >
                                {i === slots - 1 && children.length > slots
                                  ? "+" +
                                    (children.length - slots + 1) +
                                    " more"
                                  : called(n)}
                              </button>
                            ))}
                          {!showChildren && (
                            <AtlasGroup
                              items={children.slice(shown)}
                              scope={called(c.node)}
                              called={called}
                              inline={false}
                              choose={choose}
                            />
                          )}
                        </div>
                      ) : (
                        <div
                          className="territory-summary"
                          title={[
                            c.node.name,
                            inside,
                            ...(info?.entries.length
                              ? info.entries
                              : ["no entry points"]),
                          ].join(" · ")}
                        >
                          <b>{called(c.node)}</b>
                          <small>{inside}</small>
                          {!!info?.entries.length && (
                            <small>{info.entries.join(" · ")}</small>
                          )}
                        </div>
                      ))}
                  </div>
                );
              })}
            </div>
          )}
          {route && !skyline && (
            <svg
              className="particles"
              viewBox={[
                (-w / 2 - panX) / mapScale,
                (-h / 2 - panY) / mapScale,
                w / mapScale,
                h / mapScale,
              ].join(" ")}
              aria-hidden="true"
            >
              <motion.path
                key={route}
                d={route}
                fill="none"
                stroke="var(--accent)"
                vectorEffect="non-scaling-stroke"
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
                initial={reduced ? false : { pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: reduced ? 0 : 0.36, ease: "linear" }}
              />
            </svg>
          )}
        </Camera>
      </div>
      <div className="atlas-controls">
        {toolbar ? createPortal(mapTools, toolbar) : mapTools}
        <div className="atlas-levels" role="group" aria-label="Level of detail">
          {["Areas", "Folders", "Files", "Code"].map((name, i) => (
            <button
              key={name}
              aria-pressed={level === i}
              onClick={() => onLevel(i)}
            >
              {name}
            </button>
          ))}
        </div>
        <MiniMap cells={cells} w={w} h={h} selected={selected} />
      </div>
    </div>
  );
}
