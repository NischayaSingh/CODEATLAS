// The people in the streets. Small figures, like those an architect puts in a model:
// all of them are one mesh, and the graphics card moves their arms and legs.
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { along, type Walk } from "./walks";

/** A group that goes from one door to another and back, again and again. */
export type Troop = {
  walk: Walk;
  /** What they wear. Without it, everyone wears something else. */
  colour?: string;
  people: number;
  /** Units per second. */
  speed: number;
  /** Set out one after another from the first door, rather than be on the way. */
  leaving: boolean;
  /** What this group stands for, for whoever points at it. */
  about?: { from: number; to: number };
};

const MOST = 1100;
const COATS = {
  light: ["#3d5a80", "#9b4a3c", "#5f7a4b", "#c08a2e", "#40706d", "#6b4d73"],
  dark: ["#7fa3cf", "#d98672", "#9dbd83", "#e6b95c", "#7fbdb8", "#b795c2"],
};
const SKINS = ["#f1c9a5", "#d9a47a", "#b57b52", "#8a5a3b", "#5f3d29"];

/** One figure, one unit tall, with its feet at the origin and looking along z. */
function figure() {
  const part = (
    shape: THREE.BufferGeometry,
    at: [number, number, number],
    /** 1 and 2 are the legs, 3 and 4 the arms: they swing. */
    limb: number,
    /** 0 the coat, 1 skin, 2 trousers, 3 hair. */
    cloth: number,
  ) => {
    shape.translate(...at);
    const count = shape.attributes.position.count;
    const kinds = new Float32Array(count * 2);
    for (let i = 0; i < count; i++) kinds.set([limb, cloth], i * 2);
    shape.setAttribute("aPart", new THREE.BufferAttribute(kinds, 2));
    shape.deleteAttribute("uv");
    return shape.index ? shape.toNonIndexed() : shape;
  };
  const box = (w: number, h: number, d: number) =>
    new THREE.BoxGeometry(w, h, d);
  return mergeGeometries([
    part(box(0.12, 0.44, 0.15), [-0.08, 0.22, 0], 1, 2),
    part(box(0.12, 0.44, 0.15), [0.08, 0.22, 0], 2, 2),
    part(
      new THREE.CylinderGeometry(0.14, 0.19, 0.38, 7).scale(1, 1, 0.75),
      [0, 0.6, 0],
      0,
      0,
    ),
    part(box(0.08, 0.34, 0.1), [-0.21, 0.6, 0], 3, 0),
    part(box(0.08, 0.34, 0.1), [0.21, 0.6, 0], 4, 0),
    part(new THREE.IcosahedronGeometry(0.13, 1), [0, 0.9, 0], 0, 1),
    part(
      new THREE.SphereGeometry(0.145, 8, 4, 0, Math.PI * 2, 0, Math.PI * 0.45),
      [0, 0.91, -0.015],
      0,
      3,
    ),
  ]);
}

function cloth(shared: Record<string, { value: unknown }>) {
  const material = new THREE.MeshStandardMaterial({ roughness: 0.85 });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, shared);
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
        attribute vec2 aPart;
        attribute vec3 aCoat; attribute vec3 aSkin;
        attribute vec2 aStep; // how far along the stride, and how bright
        varying vec3 vCloth; varying float vBright;`,
      )
      .replace(
        "#include <beginnormal_vertex>",
        `#include <beginnormal_vertex>
        float limb = aPart.x;
        float swing = limb < 0.5 ? 0.0
          : sin(aStep.x + (limb == 1.0 || limb == 4.0 ? 0.0 : PI))
            * (limb < 2.5 ? 0.62 : 0.5);
        float hinge = limb < 2.5 ? 0.44 : 0.76;
        float c = cos(swing), s = sin(swing);
        objectNormal.yz = mat2(c, s, -s, c) * objectNormal.yz;`,
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        transformed.y -= hinge;
        transformed.yz = mat2(c, s, -s, c) * transformed.yz;
        transformed.y += hinge + abs(cos(aStep.x)) * 0.03;
        vCloth = aPart.y < 0.5 ? aCoat : aPart.y < 1.5 ? aSkin
          : aPart.y < 2.5 ? mix(aCoat, vec3(0.05, 0.06, 0.09), 0.72)
          : aSkin * 0.22;
        vBright = aStep.y;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform float uNight; varying vec3 vCloth; varying float vBright;`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        diffuseColor.rgb = vCloth;`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        totalEmissiveRadiance += vCloth * (vBright * 0.55 + uNight * 0.4);`,
      );
  };
  return material;
}

export class People {
  readonly group = new THREE.Group();
  /** Where everybody is now, as x, y, z and the troop, for pointing at them. */
  private spots = new Float32Array(MOST * 4);
  private mesh: THREE.InstancedMesh;
  private shade: THREE.InstancedMesh;
  private coat: THREE.InstancedBufferAttribute;
  private step: THREE.InstancedBufferAttribute;
  private troops: (Troop & { since: number })[] = [];
  /** Who walks where: the troop, a place in it, a size and a lane. */
  private crowd: {
    troop: number;
    place: number;
    size: number;
    lane: number;
    pace: number;
  }[] = [];

  constructor(shared: Record<string, { value: unknown }>) {
    const shape = figure();
    const skin = new THREE.InstancedBufferAttribute(
      new Float32Array(MOST * 3),
      3,
    );
    this.coat = new THREE.InstancedBufferAttribute(
      new Float32Array(MOST * 3),
      3,
    );
    this.step = new THREE.InstancedBufferAttribute(
      new Float32Array(MOST * 2),
      2,
    );
    const c = new THREE.Color();
    for (let i = 0; i < MOST; i++) {
      c.set(SKINS[(i * 7) % SKINS.length]);
      skin.setXYZ(i, c.r, c.g, c.b);
    }
    shape.setAttribute("aCoat", this.coat);
    shape.setAttribute("aSkin", skin);
    shape.setAttribute("aStep", this.step);
    this.mesh = new THREE.InstancedMesh(shape, cloth(shared), MOST);
    this.shade = new THREE.InstancedMesh(
      new THREE.CircleGeometry(0.26, 12).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({
        color: "#000",
        transparent: true,
        opacity: 0.24,
        depthWrite: false,
      }),
      MOST,
    );
    // Both stand on the same spots.
    this.shade.instanceMatrix = this.mesh.instanceMatrix;
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.step.setUsage(THREE.DynamicDrawUsage);
    this.mesh.count = this.shade.count = 0;
    this.mesh.frustumCulled = this.shade.frustumCulled = false;
    this.shade.renderOrder = 1;
    this.group.add(this.shade, this.mesh);
  }

  get walking() {
    return this.crowd.length > 0;
  }

  clear() {
    this.troops = [];
    this.crowd = [];
    this.mesh.count = this.shade.count = 0;
  }

  /** Sends more groups on their way. */
  add(troops: Troop[], tone: "light" | "dark", now: number) {
    const c = new THREE.Color();
    for (const t of troops) {
      const troop = this.troops.push({ ...t, since: now }) - 1;
      for (let k = 0; k < t.people && this.crowd.length < MOST; k++) {
        const i = this.crowd.length;
        const luck = (i * 0.6180339) % 1;
        this.crowd.push({
          troop,
          place: (k + (t.leaving ? luck * 0.35 : luck * 0.8)) / t.people,
          size: 0.88 + luck * 0.24,
          lane: 0.6 + ((i * 0.7548776) % 1) * 0.8,
          pace: (i * 0.5698402) % 1,
        });
        c.set(t.colour ?? COATS[tone][i % COATS[tone].length]);
        // Not a uniform: the same colour, a little lighter or darker.
        if (t.colour) c.offsetHSL(0, 0, (luck - 0.5) * 0.1);
        this.coat.setXYZ(i, c.r, c.g, c.b);
        this.step.setY(i, t.colour ? 1 : 0);
      }
    }
    this.coat.needsUpdate = true;
  }

  /** Puts everybody where they are at this moment. */
  move(now: number, tall: number, lane: number, still: boolean) {
    const v = new Float32Array(4);
    const m = new THREE.Matrix4(),
      turn = new THREE.Quaternion(),
      up = new THREE.Vector3(0, 1, 0),
      at = new THREE.Vector3(),
      size = new THREE.Vector3();
    const hidden = new THREE.Matrix4().makeScale(0, 0, 0);
    this.crowd.forEach((one, i) => {
      // Whoever is inside a building keeps their place in the list, unseen.
      this.spots[i * 4 + 3] = -1;
      this.mesh.setMatrixAt(i, hidden);
      const t = this.troops[one.troop];
      const way = t.walk.length;
      // There, a moment inside, back, and a moment inside again.
      const inside = t.speed * 0.8;
      const round = 2 * (way + inside);
      const gone = still ? 0 : ((now - t.since) / 1000) * t.speed;
      let s = gone - one.place * round;
      if (t.leaving && !still) {
        if (s < 0) return;
      } else s += round * 1000;
      s %= round;
      const home = s > way + inside;
      if (home) s -= way + inside;
      if (s > way) return;
      along(t.walk, home ? way - s : s, v, 0);
      const look = home ? v[3] + Math.PI : v[3];
      // Everyone keeps to the right, so the two directions pass each other.
      // Close to a door they come together.
      const near = Math.min(1, Math.min(s, way - s) / (lane * 2.5));
      const aside = -lane * one.lane * near;
      const h =
        tall * one.size * Math.min(1, 0.35 + Math.min(s, way - s) * 1.6);
      at.set(
        v[0] + Math.cos(look) * aside,
        v[1] + 0.03,
        v[2] - Math.sin(look) * aside,
      );
      m.compose(at, turn.setFromAxisAngle(up, look), size.set(h, h, h));
      this.mesh.setMatrixAt(i, m);
      this.spots.set([at.x, at.y + h * 0.5, at.z, one.troop], i * 4);
      this.step.setX(i, (s / tall) * 4.2 + one.pace * 6.3);
    });
    this.mesh.count = this.shade.count = this.crowd.length;
    this.mesh.instanceMatrix.needsUpdate = true;
    this.step.needsUpdate = true;
  }

  /** The group of whoever is drawn closest to a point of the page. */
  near(
    page: (
      x: number,
      y: number,
      z: number,
    ) => { x: number; y: number } | undefined,
    x: number,
    y: number,
    reach: number,
  ) {
    let best = reach;
    let found: { from: number; to: number; at: THREE.Vector3 } | undefined;
    for (let i = 0; i < this.crowd.length; i++) {
      const [px, py, pz, troop] = this.spots.subarray(i * 4, i * 4 + 4);
      const about = this.troops[troop]?.about;
      if (!about) continue;
      const p = page(px, py, pz);
      const far = p ? Math.hypot(p.x - x, p.y - y) : Infinity;
      if (far < best) {
        best = far;
        found = { ...about, at: new THREE.Vector3(px, py, pz) };
      }
    }
    return found;
  }

  dispose() {
    for (const m of [this.mesh, this.shade]) {
      m.geometry.dispose();
      (m.material as THREE.Material).dispose();
      m.dispose();
    }
  }
}
