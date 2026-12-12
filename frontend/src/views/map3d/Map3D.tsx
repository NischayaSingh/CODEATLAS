import React from "react";
import type { Atlas, Node } from "../../lib/client";
import type { components } from "../../api/schema";
import { tierColors } from "../architecture/ArchitectureView";
import {
  escapeXml,
  exportDrawing,
  registerDiagram,
} from "../../lib/diagramExport";
import {
  TIER_NAMES,
  type Anchor,
  type Box,
  type Camera,
  type Detail,
  type Item,
  type Link,
  type Vec,
  fit,
  fromArchitecture,
  fromGraph,
  layout,
  limit,
  neighbourhood,
  placeLabels,
  project,
  reach,
} from "./map3dModel";
import "./map3d.css";

type Model = components["schemas"]["Architecture"];
const MAX_NODES = 260;
const HOME = { yaw: -0.38, pitch: 0.42 };
// Crowded maps draw smaller nodes to leave the room to their names.
const NODE_SCALE = 0.55;
const UPSTREAM = "#b0852f";
const DOWNSTREAM = "#5580a8";
const LINKS: Record<Link["kind"], string> = {
  call: "#8a8577",
  data: "#4a8b8a",
  route: "#b0852f",
};
const TIER_FONT = "600 10px Avenir Next, Segoe UI, system-ui, sans-serif";
// Names shrink a little when the whole of a large map is in view.
const fontSize = (zoom: number) =>
  Math.max(9, Math.min(12, 12 * Math.sqrt(zoom)));

const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
function observeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.body, { attributeFilter: ["class"] });
  return () => observer.disconnect();
}
const isLight = () => document.body.classList.contains("light");
const palette = (light: boolean) =>
  light
    ? { bg: "#f5f1e8", card: "#ffffff", text: "#1f2a37", muted: "#6a6455" }
    : { bg: "#12161c", card: "#1d232b", text: "#ece5d6", muted: "#a69f8f" };

const clip = (text: string, length: number) =>
  text.length > length
    ? text.slice(0, length - 11) + "…" + text.slice(-10)
    : text;

type Curve = {
  link: Link;
  p: number[]; // start, two controls, end as x,y pairs
  state: "up" | "down" | "idle" | "faded";
};
type Frame = {
  planes: { tier: string; points: [number, number][] }[];
  curves: Curve[];
  type: number;
  dots: {
    item: Item;
    x: number;
    y: number;
    r: number;
    box: Box;
    label: string;
    faded: boolean;
    ring: string;
  }[];
};

export default function Map3D({
  repo,
  name,
  revision,
  graph,
  selected,
  highlighted,
  onSelect,
  onTrace,
}: {
  repo: string;
  name: string;
  revision: number;
  graph?: Atlas;
  selected: string;
  highlighted: string[];
  onSelect: (n: Node) => void;
  onTrace: (n: Node) => void;
}) {
  const light = React.useSyncExternalStore(observeTheme, isLight);
  const [detail, setDetail] = React.useState<Detail>("components");
  const [focus, setFocus] = React.useState("");
  const [tests, setTests] = React.useState(false);
  const [allLinks, setAllLinks] = React.useState(true);
  const [spin, setSpin] = React.useState(false);
  const [move, setMove] = React.useState(false);
  const [model, setModel] = React.useState<Model>();
  const [error, setError] = React.useState("");
  const [hover, setHover] = React.useState("");
  const [picked, setPicked] = React.useState("");
  const [size, setSize] = React.useState([0, 0]);
  const host = React.useRef<HTMLDivElement>(null);
  const canvas = React.useRef<HTMLCanvasElement>(null);

  React.useEffect(() => {
    setFocus("");
    setPicked("");
    setDetail("components");
  }, [repo]);
  // A server that stops answering must not look like a map that is still drawing.
  const [slow, setSlow] = React.useState(false);
  const [attempt, setAttempt] = React.useState(0);
  React.useEffect(() => {
    const controller = new AbortController();
    setError("");
    setModel(undefined);
    setSlow(false);
    const patience = setTimeout(() => setSlow(true), 8000);
    const query = new URLSearchParams({
      level: "components",
      focus: "",
      tests: String(tests),
      full: "true",
    });
    fetch(`/api/repos/${encodeURIComponent(repo)}/architecture?${query}`, {
      signal: controller.signal,
    })
      .then((r) => {
        if (!r.ok) throw Error("The 3D map could not be generated.");
        return r.json();
      })
      .then(setModel)
      .catch((e) => !controller.signal.aborted && setError(e.message))
      .finally(() => clearTimeout(patience));
    return () => {
      clearTimeout(patience);
      controller.abort();
    };
  }, [repo, tests, revision, attempt]);
  React.useLayoutEffect(() => {
    const element = host.current!;
    const measure = () => {
      const { width, height } = element.getBoundingClientRect();
      setSize([Math.round(width), Math.round(height)]);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const everything = React.useMemo(() => {
    if (!model) return undefined;
    if (detail === "components") return fromArchitecture(model);
    if (!graph) return undefined;
    const tierOfPath = new Map<string, string>();
    for (const c of model.components)
      if (c.tier !== "entry")
        for (const p of c.paths ?? []) tierOfPath.set(p, c.tier);
    return fromGraph(graph, detail, tierOfPath, tests);
  }, [model, graph, detail, tests]);

  // Where the code selected elsewhere (editor, search, tree) sits on this map.
  const located = React.useMemo(() => {
    if (!everything || !selected) return "";
    const direct = everything.items.find((i) => i.nodeId === selected);
    if (direct) return direct.id;
    const path = graph?.nodes.find((n) => n.id === selected)?.path;
    if (!path) return "";
    return (
      everything.items.find((i) => i.tier !== "entry" && i.paths.includes(path))
        ?.id ?? ""
    );
  }, [everything, selected, graph]);

  const shown = React.useMemo(() => {
    if (!everything) return undefined;
    const focused =
      focus && everything.items.some((i) => i.id === focus)
        ? neighbourhood(everything, focus)
        : everything;
    return {
      scene: limit(focused, MAX_NODES, located),
      total: focused.items.length,
    };
    // `located` only matters when the cap drops nodes.
  }, [
    everything,
    focus,
    everything && everything.items.length > MAX_NODES ? located : "",
  ]);
  const scene = shown?.scene;
  // Floors are shaped to the view as it is when the scene appears. Opening the
  // code drawer later only moves the camera, so nothing jumps around.
  const view = React.useRef([0, 0]);
  view.current = size;
  const ready = size[0] > 0 && size[1] > 0;
  const world = React.useMemo(
    () =>
      scene && ready
        ? layout(scene, view.current[0], view.current[1])
        : undefined,
    [scene, ready],
  );

  const cited = React.useMemo(() => {
    const found = new Set<string>();
    if (!scene || !highlighted.length) return found;
    const ids = new Set(highlighted);
    const paths = new Set(
      graph?.nodes.filter((n) => ids.has(n.id) && n.path).map((n) => n.path),
    );
    for (const i of scene.items)
      if (
        ids.has(i.nodeId) ||
        (i.tier !== "entry" && i.paths.some((p) => paths.has(p)))
      )
        found.add(i.id);
    return found;
  }, [scene, highlighted, graph]);
  const active =
    hover || (scene?.items.some((i) => i.id === picked) ? picked : located);
  const trace = React.useMemo(
    () =>
      scene && active && scene.items.some((i) => i.id === active)
        ? {
            up: reach(scene.links, active, false),
            down: reach(scene.links, active, true),
          }
        : undefined,
    [scene, active],
  );

  // The camera lives in refs so dragging never re-renders React.
  const camera = React.useRef<Camera>({ ...HOME, zoom: 1, panX: 0, panY: 0 });
  const target = React.useRef<Camera>({ ...camera.current });
  const frame = React.useRef(0);
  const memory = React.useRef(new Map<string, number>());
  const last = React.useRef<Frame>();
  const paint = React.useRef<(time: number) => void>(() => {});
  const flowing = React.useRef(false);
  const spinning = React.useRef(false);
  spinning.current = spin;

  const wake = React.useCallback(() => {
    if (frame.current) return;
    const step = (time: number) => {
      const now = camera.current,
        aim = target.current;
      let moving = false;
      if (spinning.current) {
        aim.yaw += 0.0035;
        now.yaw += 0.0035;
        moving = true;
      }
      for (const key of ["yaw", "pitch", "zoom", "panX", "panY"] as const) {
        const gap = aim[key] - now[key];
        if (!calm.matches && Math.abs(gap) > 0.001) {
          now[key] += gap * 0.2;
          moving = true;
        } else now[key] = aim[key];
      }
      paint.current(time);
      frame.current =
        moving || flowing.current ? requestAnimationFrame(step) : 0;
    };
    frame.current = requestAnimationFrame(step);
  }, []);
  React.useEffect(
    () => () => {
      cancelAnimationFrame(frame.current);
      frame.current = 0;
    },
    [],
  );

  const home = React.useCallback(
    (angle?: { yaw: number; pitch: number }, whole = false) => {
      if (!world || !size[0]) return;
      const { yaw, pitch } = angle ?? world.view;
      const floors = world.planes.flatMap((p): Vec[] => [
        [-p.w / 2.6, p.y, 0],
        [p.w / 2.6, p.y, 0],
      ]);
      const aim = fit(
        [...world.position.values(), ...floors],
        yaw,
        pitch,
        size[0],
        size[1],
        world.radius,
      );
      if (world.crowded && !whole) {
        // Open at a readable size, at the top of the building.
        const start = { yaw, pitch, zoom: 0.9, panX: 0, panY: 0 };
        const top = Math.min(
          ...[...world.position.values()].map(
            (p) => project(p, start, size[0], size[1], world.radius).y,
          ),
        );
        Object.assign(aim, { ...start, panY: 56 - top });
      }
      // Turn the short way round after spinning.
      const turns = Math.round((camera.current.yaw - aim.yaw) / (2 * Math.PI));
      camera.current.yaw -= turns * 2 * Math.PI;
      target.current = aim;
      wake();
    },
    [world, size, wake],
  );
  const placed = React.useRef<typeof world>();
  const touched = React.useRef(false);
  React.useEffect(() => {
    if (!world || !size[0]) return;
    if (placed.current !== world) {
      memory.current.clear();
      touched.current = false;
      home();
      // A new scene starts slightly further out and settles into place.
      camera.current = {
        ...target.current,
        zoom: target.current.zoom * 0.85,
        yaw: target.current.yaw - 0.18,
      };
      if (calm.matches) camera.current = { ...target.current };
      placed.current = world;
      // On a tall map, dragging should move through it.
      setMove(world.crowded);
    } else if (!touched.current) home();
    wake();
  }, [world, size, home, wake]);

  // Bring a node chosen elsewhere (search, tree, editor) into view.
  React.useEffect(() => {
    const at = located && world?.position.get(located);
    if (!at || !size[0]) return;
    const aim = target.current;
    const p = project(at, aim, size[0], size[1], world!.radius);
    if (p.x > 60 && p.x < size[0] - 60 && p.y > 30 && p.y < size[1] - 50)
      return;
    aim.panX += size[0] / 2 - p.x;
    aim.panY += size[1] / 2 - p.y;
    wake();
  }, [located, world, size, wake]);

  React.useEffect(() => {
    const element = canvas.current!;
    const context = element.getContext("2d")!;
    const [width, height] = size;
    const ratio = window.devicePixelRatio || 1;
    element.width = width * ratio;
    element.height = height * ratio;
    const colors = palette(light);
    flowing.current = !!trace && !calm.matches;

    paint.current = (time: number) => {
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, width, height);
      if (!scene || !world) return;
      const see = (v: Vec) =>
        project(v, camera.current, width, height, world.radius);
      const lit = (id: string) =>
        !trace || id === active || trace.up.has(id) || trace.down.has(id);

      const planes = world.planes.map((plane) => ({
        tier: plane.tier,
        points: [
          [-1, -1],
          [1, -1],
          [1, 1],
          [-1, 1],
        ].map(([dx, dz]) => {
          const p = see([(dx * plane.w) / 2, plane.y - 18, (dz * plane.d) / 2]);
          return [p.x, p.y] as [number, number];
        }),
      }));
      for (const plane of planes) {
        const color = tierColors[plane.tier];
        context.beginPath();
        plane.points.forEach(([x, y], i) =>
          i ? context.lineTo(x, y) : context.moveTo(x, y),
        );
        context.closePath();
        context.globalAlpha = light ? 0.1 : 0.12;
        context.fillStyle = color;
        context.fill();
        context.globalAlpha = 0.6;
        context.strokeStyle = color;
        context.lineWidth = 1;
        context.stroke();
      }
      context.font = TIER_FONT;
      const titles = planes.map((plane) => {
        const corner = plane.points.reduce((a, b) => (b[0] < a[0] ? b : a));
        const text = TIER_NAMES[plane.tier].toUpperCase();
        return {
          text,
          tier: plane.tier,
          x: Math.max(8, corner[0] - 8),
          y: corner[1] - 15,
          w: context.measureText(text).width + 8,
          h: 14,
        };
      });

      const curves: Curve[] = [];
      for (const link of scene.links) {
        const a = world.position.get(link.src),
          b = world.position.get(link.dst);
        if (!a || !b) continue;
        const state: Curve["state"] = !trace
          ? "idle"
          : (link.dst === active || trace.up.has(link.dst)) &&
              trace.up.has(link.src)
            ? "up"
            : (link.src === active || trace.down.has(link.src)) &&
                trace.down.has(link.dst)
              ? "down"
              : "faded";
        if (!allLinks && state !== "up" && state !== "down") continue;
        let c1: Vec, c2: Vec;
        if (a[1] === b[1]) {
          const lift = 30 + Math.hypot(b[0] - a[0], b[2] - a[2]) * 0.18;
          c1 = [a[0] + (b[0] - a[0]) / 4, a[1] + lift, a[2]];
          c2 = [b[0] - (b[0] - a[0]) / 4, b[1] + lift, b[2]];
        } else {
          const mid = (a[1] + b[1]) / 2;
          c1 = [a[0], mid, a[2]];
          c2 = [b[0], mid, b[2]];
        }
        curves.push({
          link,
          state,
          p: [a, c1, c2, b].flatMap((v) => {
            const p = see(v);
            return [p.x, p.y];
          }),
        });
      }
      curves.sort(
        (a, b) =>
          Number(a.state === "up" || a.state === "down") -
          Number(b.state === "up" || b.state === "down"),
      );
      const many = scene.links.length > 120;
      for (const { p, state, link } of curves) {
        const bright = state === "up" || state === "down";
        const color =
          state === "up"
            ? UPSTREAM
            : state === "down"
              ? DOWNSTREAM
              : LINKS[link.kind];
        context.globalAlpha =
          state === "faded" ? 0.06 : bright ? 0.95 : many ? 0.2 : 0.6;
        context.strokeStyle = context.fillStyle = color;
        context.lineWidth = bright
          ? 2.2
          : many
            ? 0.8
            : Math.min(2.2, 1 + Math.log1p(link.count) * 0.25);
        context.beginPath();
        context.moveTo(p[0], p[1]);
        context.bezierCurveTo(p[2], p[3], p[4], p[5], p[6], p[7]);
        if (bright && flowing.current) {
          context.setLineDash([8, 5]);
          context.lineDashOffset = -(time / 40) % 13;
        }
        context.stroke();
        context.setLineDash([]);
        // A crowd of arrow heads hides more than it shows.
        if (many && !bright) continue;
        // Arrow head just short of the target, along the curve's tangent.
        const t = 0.9,
          u = 1 - t;
        const at = (i: number) =>
          u * u * u * p[i] +
          3 * u * u * t * p[i + 2] +
          3 * u * t * t * p[i + 4] +
          t * t * t * p[i + 6];
        const x = at(0),
          y = at(1);
        const angle = Math.atan2(p[7] - y, p[6] - x);
        context.beginPath();
        context.moveTo(x + 7 * Math.cos(angle), y + 7 * Math.sin(angle));
        context.lineTo(
          x + 5 * Math.cos(angle + 2.5),
          y + 5 * Math.sin(angle + 2.5),
        );
        context.lineTo(
          x + 5 * Math.cos(angle - 2.5),
          y + 5 * Math.sin(angle - 2.5),
        );
        context.fill();
      }

      const type = fontSize(camera.current.zoom);
      const font = `500 ${type}px Avenir Next, Segoe UI, system-ui, sans-serif`;
      const longest = scene.items.length > 40 ? 17 : 30;
      context.font = font;
      const points = scene.items.map((item) => {
        const p = see(world.position.get(item.id)!);
        const base = 7 + Math.min(7, Math.sqrt(item.weight) / 2);
        const size = base * Math.sqrt(p.scale);
        const r = Math.max(
          3,
          Math.min(18, size * (world.crowded ? NODE_SCALE : 1)),
        );
        return { item, p, r, label: clip(item.name, longest) };
      });
      // Selected and nearer nodes get the best label spots.
      const order = [...points].sort(
        (a, b) =>
          Number(b.item.id === active) - Number(a.item.id === active) ||
          a.p.depth - b.p.depth,
      );
      const boxes = placeLabels(
        order.map(({ item, p, r, label }): Anchor => ({
          id: item.id,
          x: p.x,
          y: p.y,
          r,
          w: context.measureText(label).width + 10,
          h: 18,
        })),
        memory.current,
        // Keep names out from under the legend.
        [...titles, { x: 0, y: height - 44, w: 380, h: 44 }],
        { x: 4, y: 2, w: width - 8, h: height - 4 },
      );
      const dots = points
        .sort((a, b) => b.p.depth - a.p.depth)
        .map(({ item, p, r, label }) => ({
          item,
          x: p.x,
          y: p.y,
          r,
          label,
          box: boxes.get(item.id)!,
          faded: !lit(item.id),
          ring:
            item.id === active
              ? colors.text
              : cited.has(item.id)
                ? UPSTREAM
                : "",
        }));
      for (const d of dots) {
        const color = tierColors[d.item.tier] ?? tierColors.service;
        context.globalAlpha = d.faded ? 0.3 : 1;
        context.fillStyle = color;
        context.beginPath();
        if (d.item.tier === "stores")
          context.roundRect(d.x - d.r, d.y - d.r, d.r * 2, d.r * 2, 4);
        else context.arc(d.x, d.y, d.r, 0, Math.PI * 2);
        context.fill();
        if (d.ring) {
          context.strokeStyle = d.ring;
          context.lineWidth = 2;
          context.beginPath();
          context.arc(d.x, d.y, d.r + 4, 0, Math.PI * 2);
          context.stroke();
        }
      }
      context.font = font;
      context.textBaseline = "middle";
      for (const d of dots) {
        const { box } = d;
        const color = tierColors[d.item.tier] ?? tierColors.service;
        const cx = box.x + box.w / 2,
          cy = box.y + box.h / 2;
        context.globalAlpha = d.faded ? 0.45 : 1;
        // A leader line ties a moved name back to its node.
        const ex = Math.max(box.x, Math.min(d.x, box.x + box.w)),
          ey = Math.max(box.y, Math.min(d.y, box.y + box.h));
        if (Math.hypot(ex - d.x, ey - d.y) > d.r + 8) {
          context.strokeStyle = color;
          context.lineWidth = 0.8;
          context.beginPath();
          context.moveTo(d.x, d.y);
          context.lineTo(ex, ey);
          context.stroke();
        }
        context.fillStyle = colors.card;
        context.beginPath();
        context.roundRect(box.x, box.y, box.w, box.h, 2);
        context.fill();
        context.strokeStyle = d.ring || color;
        context.lineWidth = d.ring ? 1.5 : 0.6;
        context.stroke();
        context.fillStyle = colors.text;
        context.textAlign = "center";
        context.fillText(d.label, cx, cy + 0.5);
        context.textAlign = "left";
      }
      context.globalAlpha = 1;
      context.font = TIER_FONT;
      context.textBaseline = "middle";
      for (const title of titles) {
        context.fillStyle = colors.bg;
        context.beginPath();
        context.roundRect(title.x, title.y, title.w, title.h, 4);
        context.fill();
        context.fillStyle = tierColors[title.tier];
        context.fillText(title.text, title.x + 4, title.y + title.h / 2 + 0.5);
      }
      last.current = { planes, curves, dots, type };
    };
    paint.current(performance.now());
    wake();
  }, [scene, world, size, light, trace, active, cited, allLinks, wake]);
  React.useEffect(() => wake(), [spin, wake]);

  const drawing = React.useCallback(() => {
    const view = last.current;
    if (!view || !view.dots.length) return null;
    const colors = palette(light);
    const xs = [
      ...view.dots.flatMap((d) => [d.box.x, d.box.x + d.box.w]),
      ...view.planes.flatMap((p) => p.points.map((q) => q[0])),
    ];
    const ys = [
      ...view.dots.flatMap((d) => [d.box.y, d.box.y + d.box.h]),
      ...view.planes.flatMap((p) => p.points.map((q) => q[1])),
    ];
    const left = Math.min(...xs) - 24,
      top = Math.min(...ys) - 30,
      width = Math.ceil(Math.max(...xs) - left + 24),
      height = Math.ceil(Math.max(...ys) - top + 24);
    const n = (v: number) => v.toFixed(1);
    const planes = view.planes.map((p) => {
      const corner = p.points.reduce((a, b) => (b[0] < a[0] ? b : a));
      return `<polygon points="${p.points.map((q) => n(q[0]) + "," + n(q[1])).join(" ")}" fill="${tierColors[p.tier]}" fill-opacity=".07" stroke="${tierColors[p.tier]}" stroke-opacity=".4"/><text x="${n(corner[0])}" y="${n(corner[1] - 5)}" fill="${tierColors[p.tier]}" font-size="11" font-weight="600">${escapeXml(TIER_NAMES[p.tier].toUpperCase())}</text>`;
    });
    const links = view.curves.map(
      ({ p, link }) =>
        `<path data-src="${escapeXml(link.src)}" data-dst="${escapeXml(link.dst)}" d="M${n(p[0])} ${n(p[1])}C${p.slice(2).map(n).join(" ")}" fill="none" stroke="${LINKS[link.kind]}" stroke-opacity=".6" marker-end="url(#head)"/>`,
    );
    const nodes = view.dots.map((d) => {
      const color = tierColors[d.item.tier] ?? tierColors.service;
      return `<g data-node="${escapeXml(d.item.id)}"><title>${escapeXml(d.item.full)}</title><line x1="${n(d.x)}" y1="${n(d.y)}" x2="${n(d.box.x + d.box.w / 2)}" y2="${n(d.box.y + d.box.h / 2)}" stroke="${color}" stroke-width=".6"/><circle cx="${n(d.x)}" cy="${n(d.y)}" r="${n(d.r)}" fill="${color}"/><rect x="${n(d.box.x)}" y="${n(d.box.y)}" width="${n(d.box.w)}" height="${n(d.box.h)}" rx="2" fill="${colors.card}" stroke="${color}" stroke-width=".6"/><text x="${n(d.box.x + d.box.w / 2)}" y="${n(d.box.y + d.box.h / 2)}" text-anchor="middle" dominant-baseline="middle" fill="${colors.text}">${escapeXml(d.label)}</text></g>`;
    });
    return {
      svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="${n(left)} ${n(top)} ${width} ${height}" font-family="Avenir Next, Segoe UI, system-ui, sans-serif" font-size="${n(view.type)}"><defs><marker id="head" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8Z" fill="#8a8577"/></marker></defs><rect x="${n(left)}" y="${n(top)}" width="${width}" height="${height}" fill="${colors.bg}"/>${planes.join("")}${links.join("")}${nodes.join("")}</svg>`,
      width,
      height,
      name: name + " 3D map",
    };
  }, [light, name]);
  React.useEffect(() => registerDiagram(drawing), [drawing]);
  const save = (format: "svg" | "png" | "html") => {
    const made = drawing();
    if (made)
      void exportDrawing(made, format).catch((e) => setError(e.message));
  };

  // Pointer: drag rotates, shift-drag or right-drag pans, click selects.
  const drag = React.useRef<{
    x: number;
    y: number;
    moved: number;
    pan: boolean;
  }>();
  const pointerAt = (e: { clientX: number; clientY: number }) => {
    const bounds = canvas.current!.getBoundingClientRect();
    return [e.clientX - bounds.left, e.clientY - bounds.top];
  };
  function hit(x: number, y: number) {
    const dots = last.current?.dots ?? [];
    for (let i = dots.length - 1; i >= 0; i--) {
      const d = dots[i];
      if (
        Math.hypot(x - d.x, y - d.y) <= d.r + 3 ||
        (x >= d.box.x &&
          x <= d.box.x + d.box.w &&
          y >= d.box.y &&
          y <= d.box.y + d.box.h)
      )
        return d.item;
    }
    return undefined;
  }
  const zoomBy = React.useCallback(
    (factor: number, x?: number, y?: number) => {
      touched.current = true;
      const aim = target.current;
      const zoom = Math.max(0.05, Math.min(6, aim.zoom * factor));
      const ratio = zoom / aim.zoom;
      const mx = x === undefined ? 0 : x - size[0] / 2,
        my = y === undefined ? 0 : y - size[1] / 2;
      aim.panX = mx - (mx - aim.panX) * ratio;
      aim.panY = my - (my - aim.panY) * ratio;
      aim.zoom = zoom;
      wake();
    },
    [size, wake],
  );
  React.useEffect(() => {
    const element = canvas.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const [x, y] = pointerAt(e);
      zoomBy(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), x, y);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, [zoomBy]);

  const nodeOf = (item: Item) => graph?.nodes.find((n) => n.id === item.nodeId);
  function choose(item: Item) {
    setPicked(item.id);
    const node = nodeOf(item);
    if (node) onSelect(node);
  }
  function drill(item: Item) {
    const node = nodeOf(item);
    if (
      focus === item.id &&
      node &&
      ["function", "method", "paragraph", "program", "endpoint"].includes(
        node.kind,
      )
    )
      return onTrace(node);
    setFocus(item.id);
  }
  function key(e: React.KeyboardEvent) {
    const aim = target.current;
    const turn: Record<string, () => void> = {
      ArrowLeft: () => (aim.yaw -= 0.15),
      ArrowRight: () => (aim.yaw += 0.15),
      ArrowUp: () => (aim.pitch = Math.min(1.5, aim.pitch + 0.1)),
      ArrowDown: () => (aim.pitch = Math.max(-0.1, aim.pitch - 0.1)),
      "+": () => zoomBy(1.2),
      "=": () => zoomBy(1.2),
      "-": () => zoomBy(1 / 1.2),
      "0": () => home(),
      Escape: () => setFocus(""),
    };
    if (!turn[e.key]) return;
    e.preventDefault();
    touched.current = e.key !== "0";
    turn[e.key]();
    wake();
  }

  const info = scene?.items.find((i) => i.id === active);
  const focusName = everything?.items.find((i) => i.id === focus)?.name;

  return (
    <div className="map3d">
      <div className="arch-toolbar">
        <div className="segmented" role="group" aria-label="Level of detail">
          {(
            [
              ["components", "Components"],
              ["files", "Files"],
              ["symbols", "Symbols"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              aria-pressed={detail === id}
              onClick={() => {
                setFocus("");
                setPicked("");
                setDetail(id);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        {focus && (
          <button className="map3d-back" onClick={() => setFocus("")}>
            ← Whole map
          </button>
        )}
        <label className="arch-check">
          <input
            type="checkbox"
            checked={allLinks}
            onChange={(e) => setAllLinks(e.target.checked)}
          />
          All links
        </label>
        <label className="arch-check">
          <input
            type="checkbox"
            checked={tests}
            onChange={(e) => setTests(e.target.checked)}
          />
          Tests
        </label>
        <span className="arch-spacer" />
        <div className="segmented" role="group" aria-label="Camera">
          <button aria-label="Zoom out" onClick={() => zoomBy(1 / 1.25)}>
            −
          </button>
          <button
            title="Show the whole map"
            onClick={() => {
              touched.current = false;
              home(undefined, true);
            }}
          >
            Fit
          </button>
          <button aria-label="Zoom in" onClick={() => zoomBy(1.25)}>
            +
          </button>
          <button onClick={() => home({ yaw: 0, pitch: 1.5 })}>Top</button>
          <button onClick={() => home({ yaw: 0, pitch: 0.05 })}>Front</button>
          <button aria-pressed={spin} onClick={() => setSpin(!spin)}>
            Spin
          </button>
          <button
            aria-pressed={move}
            title="Drag moves the map instead of rotating it"
            onClick={() => setMove(!move)}
          >
            Move
          </button>
        </div>
        <div className="segmented" role="group" aria-label="Export diagram">
          {(["svg", "png", "html"] as const).map((f) => (
            <button
              key={f}
              disabled={!scene}
              onClick={() => save(f)}
              title={"Export this view as " + f.toUpperCase()}
            >
              {f.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      <p className="arch-hint" aria-live="polite">
        {info && trace ? (
          <>
            <b>{info.full}</b> ·{" "}
            <span style={{ color: UPSTREAM }}>{trace.up.size} upstream</span> ·{" "}
            <span style={{ color: DOWNSTREAM }}>
              {trace.down.size} downstream
            </span>
          </>
        ) : (
          `Drag to ${move ? "move" : "rotate"}, shift-drag to ${move ? "rotate" : "move"}, scroll to zoom. Click a node to open its code, double-click to see its neighbourhood.`
        )}
      </p>
      <div className="map3d-stage" ref={host}>
        <canvas
          ref={canvas}
          tabIndex={0}
          role="application"
          aria-label={`3D map of ${name}: ${scene?.items.length ?? 0} nodes and ${scene?.links.length ?? 0} links. Arrow keys rotate, plus and minus zoom, zero resets.`}
          style={{ width: size[0], height: size[1] }}
          onKeyDown={key}
          onContextMenu={(e) => e.preventDefault()}
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = {
              x: e.clientX,
              y: e.clientY,
              moved: 0,
              pan: e.button !== 0 || e.shiftKey !== move,
            };
            setSpin(false);
          }}
          onPointerMove={(e) => {
            const from = drag.current;
            if (!from) {
              const found = hit(...(pointerAt(e) as [number, number]));
              e.currentTarget.style.cursor = found ? "pointer" : "grab";
              setHover(found?.id ?? "");
              return;
            }
            const dx = e.clientX - from.x,
              dy = e.clientY - from.y;
            from.x = e.clientX;
            from.y = e.clientY;
            from.moved += Math.abs(dx) + Math.abs(dy);
            touched.current = true;
            const aim = target.current;
            if (from.pan) {
              aim.panX += dx;
              aim.panY += dy;
            } else {
              aim.yaw += dx * 0.008;
              aim.pitch = Math.max(-0.1, Math.min(1.5, aim.pitch + dy * 0.006));
            }
            e.currentTarget.style.cursor = "grabbing";
            wake();
          }}
          onPointerUp={(e) => {
            const from = drag.current;
            drag.current = undefined;
            e.currentTarget.style.cursor = "grab";
            if (!from || from.moved > 5 || e.button !== 0) return;
            const found = hit(...(pointerAt(e) as [number, number]));
            if (found) choose(found);
            else setPicked("");
          }}
          onPointerCancel={() => (drag.current = undefined)}
          onPointerLeave={() => setHover("")}
          onDoubleClick={(e) => {
            const found = hit(...(pointerAt(e) as [number, number]));
            if (found) drill(found);
          }}
        />
        {!scene && !error && (
          <div className="map3d-loading" role="status">
            <i />
            {slow && !model ? (
              <>
                The server has not answered. Check that it is still running.
                <button onClick={() => setAttempt((n) => n + 1)}>
                  Try again
                </button>
              </>
            ) : (
              "Building the 3D map…"
            )}
          </div>
        )}
        {error && <p className="arch-empty">{error}</p>}
        {scene && !scene.items.length && (
          <p className="arch-empty">Nothing to draw at this level.</p>
        )}
        {scene && (
          <div className="map3d-key" aria-hidden="true">
            <span>
              {scene.items.length} nodes · {scene.links.length} links
              {focusName ? ` around ${focusName}` : ""}
            </span>
            {shown!.total > scene.items.length && (
              <span>
                Most connected of {shown!.total}. Double-click to explore.
              </span>
            )}
            <span>
              <i style={{ background: LINKS.call }} /> calls
              <i style={{ background: LINKS.data }} /> data
              <i style={{ background: LINKS.route }} /> routes
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
