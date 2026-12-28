// A link between two buildings, laid through the streets as a lit path. Arrows on it
// run from the code that uses to the code that is used.
import * as THREE from "three";
import { STRIDE, type Walk } from "./walks";

export type Link = { from: number; to: number };
/** What all paths have in common, so that one change reaches every one of them. */
export type Common = {
  uTime: { value: number };
  /** How much of the world one pixel covers, one unit away. */
  uPixel: { value: number };
  /** How wide a path looks where the camera looks. */
  uSpan: { value: number };
  /** One path is pointed at, so the others step back. */
  uHush: { value: number };
};

const VERTEX = `
  attribute vec2 aSide; attribute vec2 aAt; // along the way, and -1 or 1 across it
  uniform float uPixel, uWide, uLane, uStreet, uLong, uLit;
  varying float vAlong, vAcross, vWide;
  void main() {
    vec4 world = modelMatrix * vec4(position, 1.0);
    float far = distance(cameraPosition, world.xyz);
    float wide = max(uWide, uPixel * far * 2.0) * (1.0 + 0.55 * uLit);
    // Paths that share a street lie side by side, and meet again at the door.
    float lane = uLane * min(wide * 2.4, uStreet)
      * smoothstep(0.0, 3.0, min(aAt.x, uLong - aAt.x));
    world.xz += aSide * (lane + aAt.y * wide);
    vAlong = aAt.x; vAcross = aAt.y; vWide = wide;
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;
const FRAGMENT = `
  uniform vec3 uColour; uniform float uTime, uSpan, uDrawn, uWay, uLit, uHush, uGhost, uNight;
  varying float vAlong, vAcross, vWide;
  void main() {
    if (vAlong > uDrawn) discard;
    float across = abs(vAcross);
    float gap = max(2.4, uSpan * 9.0);
    float p = fract((vAlong * uWay + across * uSpan * 1.6) / gap - uTime * 0.75);
    float soft = fwidth(p) * 1.2;
    float arrow = smoothstep(0.52 - soft, 0.52 + soft, p) * (1.0 - smoothstep(1.0 - soft, 1.0, p));
    float rim = smoothstep(0.62, 0.82, across);
    float head = smoothstep(uDrawn - 5.0, uDrawn, vAlong);
    vec3 bright = mix(uColour, vec3(1.0), mix(0.62, 0.45, uNight));
    vec3 colour = mix(uColour, bright, max(arrow * (1.0 - rim), head));
    float alpha = 0.86 + 0.14 * uLit;
    alpha *= mix(1.0, 0.2, uHush * (1.0 - uLit));
    alpha *= mix(1.0, 0.36 + 0.3 * uLit, uGhost);
    gl_FragColor = vec4(colour * (1.0 + 0.25 * uLit * uNight), alpha);
    #include <colorspace_fragment>
  }`;
const STOP_VERTEX = `
  uniform float uPixel, uSize; varying vec2 vAt;
  void main() {
    vec4 world = modelMatrix * vec4(0.0, 0.0, 0.0, 1.0);
    float size = max(uSize, uPixel * distance(cameraPosition, world.xyz) * 9.0);
    vAt = position.xz * 2.0;
    world.xyz += vec3(position.x, 0.0, position.z) * 2.0 * size;
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;
const STOP_FRAGMENT = `
  uniform vec3 uColour; uniform float uTime, uShown, uLit, uHush; varying vec2 vAt;
  void main() {
    float r = length(vAt), soft = fwidth(r);
    float wave = fract(uTime * 0.55);
    float dot_ = 1.0 - smoothstep(0.34 - soft, 0.34, r);
    float pip = 1.0 - smoothstep(0.16 - soft, 0.16, r);
    float ring = smoothstep(0.09, 0.0, abs(r - mix(0.34, 0.95, wave))) * (1.0 - wave);
    float alpha = max(dot_, ring * (0.6 + 0.4 * uLit)) * uShown;
    alpha *= mix(1.0, 0.2, uHush * (1.0 - uLit));
    if (alpha < 0.01) discard;
    gl_FragColor = vec4(mix(uColour, vec3(1.0), pip), alpha);
    #include <colorspace_fragment>
  }`;

export class Path {
  readonly group = new THREE.Group();
  private own: Record<string, { value: unknown }>;
  private born = performance.now();
  /** Which way "across" is, at every point. */
  private sides: Float32Array;

  constructor(
    readonly walk: Walk,
    readonly link: Link,
    private look: {
      colour: string;
      night: boolean;
      /** Half its width, and which place in the street it has. */
      wide: number;
      lane: number;
      street: number;
      /** The arrows run along the way, or against it. */
      onward: boolean;
      size: number;
      still: boolean;
    },
    private common: Common,
    order: number,
  ) {
    const p = walk.points;
    const count = p.length / 3;
    const spots = new Float32Array(count * 6),
      sides = new Float32Array(count * 4),
      at = new Float32Array(count * 4);
    this.sides = new Float32Array(count * 2);
    const lift = 0.06 + (order % 40) * 0.002;
    for (let n = 0; n < count; n++) {
      const a = Math.max(0, n - 1) * 3,
        b = Math.min(count - 1, n + 1) * 3;
      const dx = p[b] - p[a],
        dz = p[b + 2] - p[a + 2],
        far = Math.hypot(dx, dz) || 1;
      const side = [-dz / far, dx / far];
      this.sides.set(side, n * 2);
      for (const k of [0, 1]) {
        spots.set([p[n * 3], p[n * 3 + 1] + lift, p[n * 3 + 2]], n * 6 + k * 3);
        sides.set(side, n * 4 + k * 2);
        at.set([n * STRIDE, k ? 1 : -1], n * 4 + k * 2);
      }
    }
    const index: number[] = [];
    for (let n = 0; n < count - 1; n++)
      index.push(n * 2, n * 2 + 2, n * 2 + 1, n * 2 + 1, n * 2 + 2, n * 2 + 3);
    const shape = new THREE.BufferGeometry();
    shape.setAttribute("position", new THREE.BufferAttribute(spots, 3));
    shape.setAttribute("aSide", new THREE.BufferAttribute(sides, 2));
    shape.setAttribute("aAt", new THREE.BufferAttribute(at, 2));
    shape.setIndex(index);
    this.own = {
      uColour: { value: new THREE.Color(look.colour) },
      uWide: { value: look.wide },
      uLane: { value: look.lane },
      uStreet: { value: look.street },
      uLong: { value: walk.length },
      uWay: { value: look.onward ? 1 : -1 },
      uNight: { value: look.night ? 1 : 0 },
      uDrawn: { value: look.still ? 1e6 : 0 },
      uShown: { value: look.still ? 1 : 0 },
      uSize: { value: look.size },
      uLit: { value: 0 },
    };
    // Once where it can be seen, and once more, faintly, through what is before it.
    for (const ghost of [0, 1]) {
      const mesh = new THREE.Mesh(
        shape,
        new THREE.ShaderMaterial({
          transparent: true,
          depthWrite: false,
          side: THREE.DoubleSide,
          depthFunc: ghost ? THREE.GreaterDepth : THREE.LessEqualDepth,
          polygonOffset: !ghost,
          polygonOffsetFactor: -2,
          polygonOffsetUnits: -4,
          uniforms: { ...common, ...this.own, uGhost: { value: ghost } },
          vertexShader: VERTEX,
          fragmentShader: FRAGMENT,
        }),
      );
      mesh.frustumCulled = false;
      mesh.renderOrder = ghost ? 1 : 2;
      this.group.add(mesh);
    }
    // A stop before the door that it leads to.
    const stop = new THREE.Mesh(
      new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -4,
        polygonOffsetUnits: -8,
        uniforms: { ...common, ...this.own },
        vertexShader: STOP_VERTEX,
        fragmentShader: STOP_FRAGMENT,
      }),
    );
    const last = Math.max(0, count - 1 - Math.ceil(look.size / STRIDE)) * 3;
    stop.position.set(p[last], p[last + 1] + lift + 0.05, p[last + 2]);
    stop.renderOrder = 3;
    stop.frustumCulled = false;
    this.group.add(stop);
  }

  /** One moment further. Says whether there is more to come. */
  step(now: number, passed: number, lit: boolean) {
    const { uDrawn, uShown, uLit } = this.own as Record<
      string,
      { value: number }
    >;
    if (this.look.still) {
      uLit.value = lit ? 1 : 0;
      return;
    }
    const long = this.walk.length;
    // A long way is not drawn for longer, only faster.
    uDrawn.value = ((now - this.born) / 1000) * Math.max(34, long / 1.6);
    uShown.value = Math.max(0, Math.min(1, (uDrawn.value - long) / 12));
    uLit.value += ((lit ? 1 : 0) - uLit.value) * (1 - Math.exp(-passed / 90));
  }

  /** How close it is drawn to a point of the page, and where that is. */
  near(
    page: (
      x: number,
      y: number,
      z: number,
    ) => { x: number; y: number } | undefined,
    eye: THREE.Vector3,
    x: number,
    y: number,
  ) {
    const p = this.walk.points;
    const { lane, street, wide } = this.look;
    const long = this.walk.length;
    let far = Infinity;
    const at = new THREE.Vector3(),
      best = new THREE.Vector3();
    for (let n = 0; n < p.length / 3; n += 2) {
      at.fromArray(p, n * 3);
      const w = Math.max(
        wide,
        this.common.uPixel.value * eye.distanceTo(at) * 2,
      );
      const s = n * STRIDE;
      const t = Math.max(0, Math.min(1, Math.min(s, long - s) / 3));
      const aside = lane * Math.min(w * 2.4, street) * t * t * (3 - 2 * t);
      at.x += this.sides[n * 2] * aside;
      at.z += this.sides[n * 2 + 1] * aside;
      const q = page(at.x, at.y, at.z);
      const d = q ? Math.hypot(q.x - x, q.y - y) : Infinity;
      if (d < far) {
        far = d;
        best.copy(at);
      }
    }
    return { far, at: best };
  }
}
