// What the colours of the city say, and the key that explains them.
import type { Atlas } from "../lib/client";
import type { City, Role } from "./model";

export type Key = { colour: string; label: string };
export type Paint = {
  title: string;
  colours: string[];
  keys: Key[];
  /** The keys are the two ends of a scale. */
  scale?: boolean;
};

const LAYERS: Record<string, { label: string; light: string; dark: string }> = {
  entry: { label: "Entry points", light: "#b07f96", dark: "#845a70" },
  api: { label: "Interface", light: "#6f97ba", dark: "#4b6f93" },
  domain: { label: "Business logic", light: "#cf9a6c", dark: "#94683f" },
  data: { label: "Data access", light: "#6fa08d", dark: "#437364" },
  util: { label: "Shared definitions", light: "#c2b48f", dark: "#756a50" },
  store: { label: "Data stores", light: "#a9803a", dark: "#b18a45" },
  test: { label: "Tests", light: "#f2ecdf", dark: "#3a434f" },
};
const WASHES = {
  light: [
    "#6f97ba",
    "#cf9a6c",
    "#6fa08d",
    "#b07f96",
    "#c2ab63",
    "#8d8fbd",
    "#a3785c",
    "#7fa7a8",
  ],
  dark: [
    "#4b6f93",
    "#94683f",
    "#437364",
    "#7d556b",
    "#837236",
    "#5f6190",
    "#74523c",
    "#4a7273",
  ],
};
export const BARE = { light: "#f0e9da", dark: "#2a323d" };
const DEEP = { light: "#8c2f39", dark: "#e08a63" };
const SURE = { light: "#3f7a69", dark: "#7fb59f" };

export const ROLES: Record<Role, { light: string; dark: string }> = {
  changed: { light: "#b3303d", dark: "#e5636d" },
  hit: { light: "#d99a34", dark: "#e0ab4f" },
  test: { light: "#3f8a72", dark: "#6fc0a2" },
  route: { light: "#1f3a5f", dark: "#d9b566" },
  in: { light: "#b9862f", dark: "#e0ab4f" },
  out: { light: "#4678a8", dark: "#6ea3d6" },
  area: { light: "#1f3a5f", dark: "#d9b566" },
  home: { light: "#1f3a5f", dark: "#d9b566" },
  // Not amber in the dark, or it would look like one of those that use it.
  own: { light: "#1f3a5f", dark: "#f4efe4" },
};
export const roleKeys: Record<string, [Role, string][]> = {
  impact: [
    ["changed", "What you change"],
    ["hit", "What it can break"],
    ["test", "Tests to run"],
  ],
  route: [["route", "On the way"]],
  near: [
    ["own", "The file you clicked"],
    ["in", "Uses this file"],
    ["out", "This file uses"],
  ],
  folder: [
    ["in", "Uses this folder"],
    ["out", "This folder uses"],
  ],
  area: [["area", "Could be split off"]],
};

export function mix(a: string, b: string, t: number) {
  const part = (s: string, i: number) => parseInt(s.slice(i, i + 2), 16);
  return (
    "#" +
    [1, 3, 5]
      .map((i) =>
        Math.round(part(a, i) + (part(b, i) - part(a, i)) * t)
          .toString(16)
          .padStart(2, "0"),
      )
      .join("")
  );
}

type Tone = "light" | "dark";

export function byLayer(city: City, tone: Tone): Paint {
  const used = new Set(
    city.buildings.map((b) => (b.layer in LAYERS ? b.layer : "domain")),
  );
  return {
    title: "Layer",
    colours: city.buildings.map(
      (b) => (LAYERS[b.layer] ?? LAYERS.domain)[tone],
    ),
    keys: Object.entries(LAYERS)
      .filter(([name]) => used.has(name))
      .map(([, l]) => ({ colour: l[tone], label: l.label })),
  };
}

const LANGUAGES: Record<string, string> = {
  py: "Python",
  ts: "TypeScript, JavaScript",
  sol: "Solidity",
  java: "Java",
  cbl: "COBOL",
  jcl: "JCL",
  f: "FORTRAN",
};
const SCALES: Record<string, [string, string, string]> = {
  complexity: ["Complexity", "Simple", "Complex"],
  churn_90d: ["Changes in 90 days", "Untouched", "Changed most"],
  hotspot_score: ["Risky and often changed", "Calm", "Hot"],
  top_author_share: ["Main author's share", "Shared work", "One author"],
  "ghost towns": ["Unused code", "In use", "Unused"],
  "change coupling": ["Changes together", "On its own", "With others"],
  test_refs: ["Tests that reach it", "None", "Many"],
};

/** Colours from one of the X-ray lenses. A file takes the highest of its parts. */
export function byLens(
  city: City,
  graph: Atlas,
  lens: string,
  values: Record<string, string | number>,
  tone: Tone,
): Paint | undefined {
  if (lens === "layer" || !Object.keys(values).length) return undefined;
  if (lens === "domain" || lens === "language") {
    const names = city.buildings.map((b) => String(values[b.id] ?? ""));
    const often = new Map<string, number>();
    names.forEach((n, i) => {
      if (n && !city.buildings[i].store) often.set(n, (often.get(n) ?? 0) + 1);
    });
    const order = [...often].sort((a, b) => b[1] - a[1]).map(([n]) => n);
    const wash = (n: string) => {
      const i = order.indexOf(n);
      return i < 0 || i >= WASHES[tone].length ? BARE[tone] : WASHES[tone][i];
    };
    const said = (n: string) =>
      lens === "language" ? (LANGUAGES[n] ?? n) : n.split("#").pop()!;
    const keys = order
      .slice(0, WASHES[tone].length)
      .map((n) => ({ colour: wash(n), label: said(n) }));
    if (order.length > WASHES[tone].length)
      keys.push({ colour: BARE[tone], label: "Others" });
    return {
      title: lens === "domain" ? "Domain" : "Language",
      colours: names.map((n, i) =>
        city.buildings[i].store ? LAYERS.store[tone] : wash(n),
      ),
      keys,
    };
  }
  const [title, low, high] = SCALES[lens] ?? [lens, "Low", "High"];
  const peak = city.buildings.map(() => 0);
  for (const n of graph.nodes) {
    const at = city.where.get(n.id);
    const v = Number(values[n.id] ?? 0);
    if (at && v > peak[at.building]) peak[at.building] = v;
  }
  // One extreme file must not make all the others look alike.
  const sorted = peak.filter((v) => v > 0).sort((a, b) => a - b);
  const top = sorted[Math.floor(sorted.length * 0.95)] || 1;
  const good = lens === "test_refs";
  const end = good ? SURE[tone] : DEEP[tone];
  return {
    title,
    scale: true,
    colours: peak.map((v, i) =>
      city.buildings[i].store
        ? BARE[tone]
        : mix(BARE[tone], end, Math.sqrt(Math.min(1, v / top))),
    ),
    keys: [
      { colour: BARE[tone], label: low },
      { colour: end, label: high },
    ],
  };
}

/** How much of what a file links to is proven from the source. */
export function byProof(city: City, graph: Atlas, tone: Tone): Paint {
  const all = city.buildings.map(() => 0),
    proven = city.buildings.map(() => 0);
  for (const e of graph.edges) {
    if (e.kind === "CONTAINS" || e.kind === "CO_CHANGES") continue;
    const at = city.where.get(e.src);
    if (!at) continue;
    all[at.building]++;
    if (e.resolution === "exact" || e.resolution === "import")
      proven[at.building]++;
  }
  return {
    title: "Links followed to their target",
    scale: true,
    colours: all.map((n, i) =>
      mix(BARE[tone], SURE[tone], n ? proven[i] / n : 0),
    ),
    keys: [
      { colour: BARE[tone], label: "None" },
      { colour: SURE[tone], label: "All" },
    ],
  };
}
