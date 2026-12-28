// What lies between the buildings: streets, trees and lamps.
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { City } from "./model";
import { mix } from "./paint";
import type { Walks } from "./walks";

type Tone = "light" | "dark";
const LOOK = {
  light: {
    road: "#c3bfb4",
    kerb: "#a49d8c",
    dash: "#fffdf6",
    plot: "#e4dfc9",
    lawn: "#cfd8b4",
    crown: ["#7f9a5f", "#91a96b", "#6c8a5a", "#a3a765"],
    trunk: "#7d6547",
    pole: "#5b564a",
    bulb: "#fff4d6",
  },
  dark: {
    road: "#0d1219",
    kerb: "#3a4454",
    dash: "#7c7355",
    plot: "#1d2530",
    lawn: "#1d2f2c",
    crown: ["#2f5a4a", "#386653", "#274c42", "#41684c"],
    trunk: "#3c3328",
    pole: "#59606e",
    bulb: "#ffd48a",
  },
};
export type Spot = { x: number; z: number; y: number; size: number };

/** Places for trees and lamps, always the same ones for the same city. */
export function furnish(city: City, walks: Walks, tall: number) {
  const luck = (n: number) => {
    const v = Math.sin(n * 127.1 + 311.7) * 43758.5453;
    return v - Math.floor(v);
  };
  const lamps: Spot[] = [],
    trees: Spot[] = [];
  // Lamps stand at the kerb, on alternate sides.
  const every = Math.max(5, tall * 6);
  city.streets.forEach((s, k) => {
    const far = Math.hypot(s.x1 - s.x0, s.z1 - s.z0);
    if (far < every * 0.8 || lamps.length > 420) return;
    const [ux, uz] = [(s.x1 - s.x0) / far, (s.z1 - s.z0) / far];
    const many = Math.floor(far / every);
    for (let i = 0; i < many; i++) {
      const t = ((i + 0.5) / many) * far;
      const side = ((i + k) % 2 ? 1 : -1) * (s.wide / 2 + tall * 0.12);
      const x = s.x0 + ux * t - uz * side,
        z = s.z0 + uz * t + ux * side;
      if (walks.free(x, z))
        lamps.push({ x, z, y: walks.height(x, z), size: tall });
    }
  });
  // Trees grow on the land that a building leaves free.
  city.buildings.forEach((b, k) => {
    if (b.store || trees.length > 700) return;
    const room = b.plot.w * b.plot.d - b.w * b.d;
    const many = Math.min(5, Math.floor(room / (tall * tall * 2.2)));
    for (let i = 0; i < many; i++) {
      const n = k * 11 + i;
      const size = tall * (0.9 + luck(n + 0.3) * 0.8);
      const x = b.x + (luck(n) - 0.5) * (b.plot.w - size * 0.5),
        z = b.z + (luck(n + 0.6) - 0.5) * (b.plot.d - size * 0.5);
      const clear = size * 0.36;
      if (
        Math.abs(x - b.x) < b.w / 2 + clear &&
        Math.abs(z - b.z) < b.d / 2 + clear
      )
        continue;
      if (!walks.free(x, z)) continue;
      trees.push({ x, z, y: b.y, size });
    }
  });
  return { lamps, trees };
}

/** The whole city from above, as a picture that is laid over the ground. */
export function plan(
  city: City,
  tone: Tone,
  colours: { ground: string; step: string },
  lamps: Spot[],
  most: number,
) {
  const look = LOOK[tone];
  const rim = 2.5;
  const wide = city.width + rim * 2,
    deep = city.depth + rim * 2;
  const scale = most / wide;
  const canvas = document.createElement("canvas");
  canvas.width = most;
  canvas.height = Math.round(deep * scale);
  const pen = canvas.getContext("2d")!;
  pen.scale(scale, scale);
  pen.translate(wide / 2, deep / 2);
  const rect = (
    x: number,
    z: number,
    w: number,
    d: number,
    colour: string,
    round = 0,
  ) => {
    pen.fillStyle = colour;
    pen.beginPath();
    pen.roundRect(x - w / 2, z - d / 2, w, d, Math.min(round, w / 2, d / 2));
    pen.fill();
  };
  rect(0, 0, wide, deep, colours.ground);
  for (const d of [...city.districts].sort((a, b) => a.depth - b.depth))
    rect(
      d.x,
      d.z,
      d.w,
      d.d,
      mix(colours.ground, colours.step, Math.min(1, d.depth * 0.34)),
    );
  // First every kerb and then every road, so that crossings stay open.
  pen.lineCap = "square";
  for (const [colour, more] of [
    [look.kerb, 1.16],
    [look.road, 1],
  ] as const) {
    pen.strokeStyle = colour;
    for (const s of city.streets) {
      pen.lineWidth = s.wide * more;
      pen.beginPath();
      pen.moveTo(s.x0, s.z0);
      pen.lineTo(s.x1, s.z1);
      pen.stroke();
    }
  }
  for (const b of city.buildings) {
    if (b.store) continue;
    const { x, z, w, d } = b.plot;
    const round = Math.min(w, d) * 0.08;
    rect(x, z, w, d, b.layer === "test" ? look.plot : look.lawn, round);
    // Paving around the house, from which its doors open.
    const path = Math.min(w, d) * 0.07;
    rect(b.x, b.z, b.w + path * 2, b.d + path * 2, look.plot, round / 2);
  }
  // A dashed line down the middle, in step from one stretch to the next.
  pen.lineCap = "butt";
  pen.strokeStyle = look.dash;
  for (const s of city.streets) {
    const dash = Math.max(0.5, s.wide * 0.8);
    pen.lineWidth = s.wide * 0.07;
    pen.setLineDash([dash, dash]);
    pen.lineDashOffset = s.x0 === s.x1 ? s.z0 : s.x0;
    pen.beginPath();
    pen.moveTo(s.x0, s.z0);
    pen.lineTo(s.x1, s.z1);
    pen.stroke();
  }
  pen.setLineDash([]);
  if (tone === "dark") {
    pen.globalCompositeOperation = "lighter";
    for (const l of lamps) {
      const far = l.size * 2.6;
      const glow = pen.createRadialGradient(l.x, l.z, 0, l.x, l.z, far);
      glow.addColorStop(0, "rgba(255, 196, 110, 0.42)");
      glow.addColorStop(0.35, "rgba(255, 184, 96, 0.16)");
      glow.addColorStop(1, "rgba(255, 176, 88, 0)");
      pen.fillStyle = glow;
      pen.fillRect(l.x - far, l.z - far, far * 2, far * 2);
    }
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 8;
  return { map, wide, deep };
}

/** Paper that shows the plan on every side that faces up. */
export function paving(
  sheet: { map: THREE.Texture; wide: number; deep: number },
  shared: Record<string, { value: unknown }>,
  side: string,
) {
  const material = new THREE.MeshStandardMaterial({ roughness: 1 });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, shared, {
      uPlan: { value: sheet.map },
      uSize: { value: new THREE.Vector2(sheet.wide, sheet.deep) },
      uSide: { value: new THREE.Color(side) },
    });
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        "#include <common>\nvarying vec3 vWorld; varying float vUp;",
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        vec4 lies = vec4(position, 1.0);
        #ifdef USE_INSTANCING
          lies = instanceMatrix * lies;
        #endif
        vWorld = (modelMatrix * lies).xyz; vUp = normal.y;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform sampler2D uPlan; uniform vec2 uSize; uniform vec3 uSide;
        uniform vec4 uOver; uniform vec4 uInside; uniform vec3 uMark;
        uniform float uNight;
        varying vec3 vWorld; varying float vUp;
        // How deep a point lies inside a rectangle, or below zero outside of it.
        float within(vec4 r, vec2 p) {
          vec2 d = r.zw * 0.5 - abs(p - r.xy);
          return min(d.x, d.y);
        }`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        diffuseColor.rgb = uSide;
        if (vUp > 0.5) {
          vec2 uv = vWorld.xz / uSize + 0.5;
          diffuseColor.rgb = texture2D(uPlan, vec2(uv.x, 1.0 - uv.y)).rgb;
        }
        float lit = 0.0;
        if (uOver.z > 0.0) lit = max(lit, 0.10 * step(0.0, within(uOver, vWorld.xz)));
        if (uInside.z > 0.0) {
          float deep = within(uInside, vWorld.xz);
          lit = max(lit, step(0.0, deep) * mix(0.16, 0.85, 1.0 - smoothstep(0.25, 0.5, deep)));
        }
        diffuseColor.rgb = mix(diffuseColor.rgb, uMark, lit);`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        totalEmissiveRadiance += diffuseColor.rgb * uNight * (0.22 + lit * 0.5);`,
      );
  };
  return material;
}

/** Many of one shape, whose parts have colours of their own. */
function scatter(shape: THREE.BufferGeometry, spots: Spot[], glow: boolean) {
  const mesh = new THREE.InstancedMesh(
    shape,
    glow
      ? new THREE.MeshBasicMaterial({ vertexColors: true })
      : new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95 }),
    spots.length,
  );
  const m = new THREE.Matrix4();
  spots.forEach((s, i) => {
    m.makeRotationY(i * 2.4)
      .scale(new THREE.Vector3(s.size, s.size, s.size))
      .setPosition(s.x, s.y, s.z);
    mesh.setMatrixAt(i, m);
  });
  mesh.castShadow = !glow;
  mesh.receiveShadow = !glow;
  mesh.frustumCulled = false;
  mesh.name = "after";
  return mesh;
}
function tinted(shape: THREE.BufferGeometry, colour: string) {
  const c = new THREE.Color(colour);
  const count = shape.attributes.position.count;
  const all = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) all.set([c.r, c.g, c.b], i * 3);
  shape.setAttribute("color", new THREE.BufferAttribute(all, 3));
  return shape.index ? shape.toNonIndexed() : shape;
}

export function planted(
  { lamps, trees }: ReturnType<typeof furnish>,
  tone: Tone,
) {
  const look = LOOK[tone];
  const made: THREE.InstancedMesh[] = [];
  if (trees.length)
    // Several crowns, so that no two neighbours are the same green.
    look.crown.forEach((green, kind) => {
      const some = trees.filter((_, i) => i % look.crown.length === kind);
      if (!some.length) return;
      const crown =
        kind % 2
          ? new THREE.ConeGeometry(0.3, 0.95, 7).translate(0, 0.72, 0)
          : new THREE.IcosahedronGeometry(0.36, 1).translate(0, 0.72, 0);
      made.push(
        scatter(
          mergeGeometries([
            tinted(
              new THREE.CylinderGeometry(0.04, 0.06, 0.42, 5).translate(
                0,
                0.21,
                0,
              ),
              look.trunk,
            ),
            tinted(crown, green),
          ]),
          some,
          false,
        ),
      );
    });
  if (lamps.length) {
    made.push(
      scatter(
        tinted(
          new THREE.CylinderGeometry(0.025, 0.045, 1.5, 5).translate(
            0,
            0.75,
            0,
          ),
          look.pole,
        ),
        lamps,
        false,
      ),
      scatter(
        tinted(
          new THREE.SphereGeometry(
            tone === "dark" ? 0.13 : 0.1,
            8,
            6,
          ).translate(0, 1.55, 0),
          look.bulb,
        ),
        lamps,
        true,
      ),
    );
  }
  return made;
}
