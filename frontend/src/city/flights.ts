// The links of a story overhead. Paper planes fly from roof to roof, and each one is a
// call in the code, on its way from the code that makes it to the code that is called.
import * as THREE from "three";
import type { Common, Link } from "./paths";

export type Point = [number, number, number];
export type Route = {
  link: Link;
  /** From one roof to the other, and four points between that draw the way to them.
   *  Routes that share these fly together until they are nearly there. */
  way: Point[];
  colour: string;
  /** How many places in the code it stands for. */
  count: number;
  /** It carries the change itself, so it is drawn heavier. */
  strong: boolean;
};
/** What is flown: the links of a story, a hint of what a click would show, or only
 *  some traffic over a city at rest. */
export type Kind = "story" | "hint" | "rest";

const SHARES = [1, 5, 10, 10, 5, 1];
/** Where a route is after a share of its way. The shader does the same sum. */
export function over(way: Point[], t: number): Point {
  const at: Point = [0, 0, 0];
  way.forEach((p, i) => {
    const k = SHARES[i] * Math.pow(1 - t, 5 - i) * Math.pow(t, i);
    for (let n = 0; n < 3; n++) at[n] += p[n] * k;
  });
  return at;
}
/** From roof to roof by way of two points in the air. */
export function rise(from: Point, up: Point, down: Point, to: Point): Point[] {
  const part = (a: Point, b: Point): Point => [
    a[0] + (b[0] - a[0]) * 0.6,
    a[1] + (b[1] - a[1]) * 0.75,
    a[2] + (b[2] - a[2]) * 0.6,
  ];
  return [from, part(from, up), up, down, part(to, down), to];
}

const PARTS = 60,
  ROUND = 6;
const VERTEX = `
  attribute vec3 aP0, aP1, aP2, aP3, aP4, aP5, aTint;
  attribute vec3 aMake; // half its width, how many planes fly on it, how long it is
  attribute vec3 aNow; // how much is drawn, lit, how far the planes are
  uniform float uPixel;
  varying float vAlong, vBehind; varying vec3 vTint; varying vec3 vNow;
  vec3 over(float t) {
    float s = 1.0 - t;
    float s2 = s * s, t2 = t * t;
    return aP0 * (s2 * s2 * s) + aP1 * (5.0 * s2 * s2 * t) + aP2 * (10.0 * s2 * s * t2)
      + aP3 * (10.0 * s2 * t2 * t) + aP4 * (5.0 * s * t2 * t2) + aP5 * (t2 * t2 * t);
  }
  void main() {
    float t = position.x, lit = aNow.y;
    vec3 at = over(t);
    vec3 way = normalize(over(min(1.0, t + 0.01)) - over(max(0.0, t - 0.01)));
    // Any direction will do for a thin round line, as long as it is not its own.
    vec3 side = normalize(cross(way, vec3(0.36, 0.17, 0.92)));
    vec3 out_ = side * position.y + cross(side, way) * position.z;
    // How far behind the next plane this is: the trail grows thinner with it.
    float behind = (1.0 - fract(t * aMake.y - aNow.z)) / aMake.y * aMake.z;
    float trail = exp(-behind / min(9.0, aMake.z * 0.2));
    float wide = max(aMake.x, uPixel * distance(cameraPosition, at) * (0.35 + 5.0 * aMake.x));
    at += out_ * wide * (0.75 + 0.8 * trail + 0.8 * lit);
    vAlong = t; vBehind = behind / min(9.0, aMake.z * 0.2); vTint = aTint; vNow = aNow;
    gl_Position = projectionMatrix * viewMatrix * vec4(at, 1.0);
  }`;
const FRAGMENT = `
  uniform float uNight, uHush, uShow, uGhost, uRest;
  varying float vAlong, vBehind; varying vec3 vTint; varying vec3 vNow;
  void main() {
    if (vAlong > vNow.x) discard;
    float lit = vNow.y, trail = exp(-vBehind);
    // The end of a route that is being drawn runs ahead like a spark.
    trail = max(trail, smoothstep(vNow.x - 0.1, vNow.x, vAlong) * step(vNow.x, 0.999));
    // At rest there is no line, only what a plane leaves behind.
    float line = mix(mix(0.42, 0.36, uNight), 0.0, uRest);
    line = mix(line, 0.9, lit);
    float alpha = max(line, trail * mix(0.95, 0.6, uRest));
    vec3 colour = mix(vTint, mix(vTint * 0.8, mix(vTint, vec3(1.0), 0.35), uNight), trail);
    alpha *= mix(1.0, 0.13, uHush * (1.0 - lit)) * uShow;
    alpha *= mix(1.0, 0.35 * lit, uGhost);
    if (alpha < 0.004) discard;
    gl_FragColor = vec4(colour, alpha);
    #include <colorspace_fragment>
  }`;
const PLANE_VERTEX = `
  attribute float aPaper, aSeen; attribute vec3 aHue;
  varying vec3 vHue; varying float vLight, vSeen, vPaper;
  void main() {
    vec4 at = modelMatrix * instanceMatrix * vec4(position, 1.0);
    vec3 n = normalize(mat3(instanceMatrix) * normal);
    vLight = 0.72 + 0.28 * abs(dot(n, normalize(vec3(-0.45, 0.8, 0.35))));
    vHue = aHue; vSeen = aSeen; vPaper = aPaper;
    gl_Position = projectionMatrix * viewMatrix * at;
  }`;
const PLANE_FRAGMENT = `
  uniform float uNight; varying vec3 vHue; varying float vLight, vSeen, vPaper;
  void main() {
    if (vSeen < 0.01) discard;
    // Coloured paper by day. By night it carries its own light.
    vec3 day = mix(vHue * 0.55, mix(vHue, vec3(1.0), 0.1), vPaper);
    vec3 night = mix(vHue, vec3(1.0), 0.3 + 0.5 * vPaper);
    gl_FragColor = vec4(mix(day, night, uNight) * vLight, vSeen);
    #include <colorspace_fragment>
  }`;

/** A sheet of paper, folded into a plane that points along z. */
function paper() {
  const nose = [0, 0, 0.62],
    left = [-0.46, 0.12, -0.42],
    right = [0.46, 0.12, -0.42],
    fold = [0, 0, -0.34],
    keel = [0, -0.24, -0.38];
  const shape = new THREE.BufferGeometry();
  shape.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(
      [nose, left, fold, nose, fold, right, nose, fold, keel].flat(),
      3,
    ),
  );
  shape.setAttribute(
    "aPaper",
    new THREE.Float32BufferAttribute([1, 1, 1, 0.8, 0.8, 0.8, 0, 0, 0], 1),
  );
  shape.computeVertexNormals();
  return shape;
}

type Line = Route & {
  key: string;
  long: number;
  start: number;
  drawn: number;
  lit: number;
  /** How many planes are in the air, and how many have set off so far. */
  planes: number;
  gone: number;
};
const name = (l: Link) => l.from + ">" + l.to;
const share = (v: number) => Math.max(0, Math.min(1, v));

export class Flights {
  readonly group = new THREE.Group();
  kind: Kind = "story";
  private lines: Line[] = [];
  private shape?: THREE.InstancedBufferGeometry;
  private meshes: THREE.Mesh[];
  private sheets?: THREE.InstancedMesh;
  private sheet = paper();
  private paint: THREE.ShaderMaterial;
  private show = { value: 1 };
  private rest = { value: 0 };
  private after?: () => void;
  /** Where every plane is, for the pointer. */
  private spots: { line: Line; id: number; at: THREE.Vector3; size: number }[] =
    [];
  /** The plane that the camera follows, and how fast it goes. */
  private ridden?: { line: Line; id: number; speed: number };

  constructor(
    private common: Common,
    night: { value: number },
    /** They stay where they are. */
    public still: boolean,
  ) {
    // Once where it can be seen. A route that is lit shows through what hides it.
    this.meshes = [0, 1].map((ghost) => {
      const mesh = new THREE.Mesh(
        new THREE.BufferGeometry(),
        new THREE.ShaderMaterial({
          transparent: true,
          depthWrite: false,
          depthFunc: ghost ? THREE.GreaterDepth : THREE.LessEqualDepth,
          uniforms: {
            uPixel: common.uPixel,
            uHush: common.uHush,
            uNight: night,
            uShow: this.show,
            uRest: this.rest,
            uGhost: { value: ghost },
          },
          vertexShader: VERTEX,
          fragmentShader: FRAGMENT,
        }),
      );
      mesh.frustumCulled = false;
      mesh.renderOrder = 5 - ghost;
      mesh.visible = false;
      this.group.add(mesh);
      return mesh;
    });
    this.paint = new THREE.ShaderMaterial({
      transparent: true,
      side: THREE.DoubleSide,
      uniforms: { uNight: night },
      vertexShader: PLANE_VERTEX,
      fragmentShader: PLANE_FRAGMENT,
    });
  }

  get count() {
    return this.lines.length;
  }
  /** The links of the story. A hint and mere traffic are none. */
  get list() {
    return this.kind === "story" ? this.lines : [];
  }
  find(link: Link) {
    return this.lines.find((l) => l.key === name(link));
  }

  /** Flies these routes. One that was flown already goes on as it was. */
  set(routes: Route[], kind: Kind = "story") {
    const now = performance.now();
    const old = new Map(this.lines.map((l) => [l.key, l]));
    this.after = this.ridden = undefined;
    this.kind = kind;
    this.show.value = kind === "rest" && !this.still ? 0 : 1;
    this.rest.value = kind === "rest" ? 1 : 0;
    this.spots = [];
    this.lines = routes.map((route, n) => {
      const key = name(route.link);
      const before = kind === "story" ? old.get(key) : undefined;
      let long = 0;
      for (let i = 0; i < 16; i++) {
        const [a, b] = [over(route.way, i / 16), over(route.way, (i + 1) / 16)];
        long += Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
      }
      return {
        ...route,
        key,
        long,
        start:
          before?.start ?? now + Math.min(600, n * (kind === "hint" ? 8 : 25)),
        drawn: this.still || kind === "rest" ? 1 : (before?.drawn ?? 0),
        lit: before?.lit ?? 0,
        // One is enough to show which way it goes. More would only be a crowd.
        planes: 1,
        gone: before?.gone ?? 7 + ((n * 0.618 + 0.25) % 1),
      };
    });
    this.shape?.dispose();
    this.shape = undefined;
    if (this.sheets) this.group.remove(this.sheets);
    this.sheets?.dispose();
    this.sheets = undefined;
    for (const m of this.meshes) m.visible = this.lines.length > 0;
    if (!this.lines.length) return;

    const shape = new THREE.InstancedBufferGeometry();
    const spots: number[] = [],
      index: number[] = [];
    for (let i = 0; i <= PARTS; i++)
      for (let k = 0; k <= ROUND; k++) {
        const turn = (k / ROUND) * 2 * Math.PI;
        spots.push(i / PARTS, Math.cos(turn), Math.sin(turn));
        if (i === PARTS || k === ROUND) continue;
        const a = i * (ROUND + 1) + k,
          b = a + ROUND + 1;
        index.push(a, b, a + 1, a + 1, b, b + 1);
      }
    shape.setAttribute("position", new THREE.Float32BufferAttribute(spots, 3));
    shape.setIndex(index);
    const many = (size: number, of: (l: Line) => number[]) =>
      new THREE.InstancedBufferAttribute(
        new Float32Array(this.lines.flatMap(of)),
        size,
      );
    const tint = new THREE.Color();
    const hue = (l: Line) => tint.set(l.colour).toArray() as number[];
    for (let i = 0; i < 6; i++)
      shape.setAttribute(
        "aP" + i,
        many(3, (l) => l.way[i]),
      );
    shape.setAttribute("aTint", many(3, hue));
    shape.setAttribute(
      "aMake",
      many(3, (l) => [
        l.strong ? 0.22 : 0.08 + 0.08 * Math.min(1, Math.log2(1 + l.count) / 6),
        l.planes,
        l.long,
      ]),
    );
    shape.setAttribute(
      "aNow",
      many(3, () => [0, 0, 0]),
    );
    shape.instanceCount = this.lines.length;
    this.shape = shape;
    for (const m of this.meshes) m.geometry = shape;

    const all = this.lines.reduce((n, l) => n + l.planes, 0);
    this.sheet.setAttribute(
      "aHue",
      new THREE.InstancedBufferAttribute(
        new Float32Array(
          this.lines.flatMap((l) => Array(l.planes).fill(hue(l)).flat()),
        ),
        3,
      ),
    );
    this.sheet.setAttribute(
      "aSeen",
      new THREE.InstancedBufferAttribute(new Float32Array(all), 1),
    );
    this.sheets = new THREE.InstancedMesh(this.sheet, this.paint, all);
    this.sheets.frustumCulled = false;
    this.sheets.renderOrder = 6;
    this.group.add(this.sheets);
  }

  /** Lets them fade away, and then does what comes next. */
  fade(then: () => void) {
    if (this.still || !this.lines.length) then();
    else this.after = then;
  }

  /** One moment further. The planes of the link that is pointed at slow down, so that
   *  one of them can be caught. */
  step(
    now: number,
    passed: number,
    eye: THREE.Vector3,
    lit?: (l: Link) => boolean,
    slow?: Link,
  ) {
    const goal = this.after ? 0 : 1;
    if (this.show.value !== goal)
      this.show.value = share(
        this.show.value + ((goal ? 1 : -1) * passed) / (goal ? 500 : 180),
      );
    if (this.after && !this.show.value) return this.after();
    for (const l of this.lines) {
      const on = lit?.(l.link) ? 1 : 0;
      if (this.still) {
        l.lit = on;
        l.drawn = 1;
        continue;
      }
      l.lit += (on - l.lit) * (1 - Math.exp(-passed / 90));
      l.drawn = Math.max(
        l.drawn,
        1 - Math.pow(1 - share((now - l.start) / 700), 3),
      );
      let pace = Math.max(9, Math.min(24, l.long / 5));
      if (slow && name(slow) === l.key) pace *= 0.16;
      if (this.ridden?.line === l) pace = this.ridden.speed;
      l.gone += ((passed / 1000) * pace * l.planes) / l.long;
    }
    this.write(eye);
  }

  private write(eye: THREE.Vector3) {
    if (!this.shape || !this.sheets) return;
    const state = this.shape.getAttribute("aNow"),
      seen = this.sheet.getAttribute("aSeen");
    const m = new THREE.Matrix4(),
      f = new THREE.Vector3(),
      side = new THREE.Vector3(),
      up = new THREE.Vector3();
    this.spots = [];
    let n = 0;
    this.lines.forEach((l, i) => {
      state.setXYZ(i, l.drawn, l.lit, l.gone % 1);
      for (let k = 0; k < l.planes; k++, n++) {
        const t = ((l.gone % 1) + k) / l.planes;
        const at = new THREE.Vector3(...over(l.way, t));
        f.set(...over(l.way, Math.min(1, t + 0.02)));
        f.sub(up.set(...over(l.way, Math.max(0, t - 0.02)))).normalize();
        // Straight up there is no level, so it keeps facing where it is going.
        side
          .set(f.z, 0, -f.x)
          .addScaledVector(
            up.set(l.way[5][2] - l.way[0][2], 0, l.way[0][0] - l.way[5][0]),
            0.004,
          );
        if (side.lengthSq() < 1e-8) side.set(1, 0, 0);
        side.normalize();
        up.crossVectors(f, side).normalize();
        // It leans into its turns.
        const [ax, , az] = over(l.way, Math.min(1, t + 0.08)),
          [bx, , bz] = over(l.way, t);
        const turn = share(
          0.5 + ((ax - bx) * side.x + (az - bz) * side.z) / (l.long * 0.08 + 1),
        );
        const lean = (turn - 0.5) * 1.6;
        const right = side.clone().multiplyScalar(Math.cos(lean));
        right.addScaledVector(up, -Math.sin(lean));
        up.crossVectors(f, right);
        // Far away it is drawn larger, or nobody would see it, and close by smaller,
        // so that it does not hide what it flies over.
        const dot = this.common.uPixel.value * eye.distanceTo(at);
        const most = this.ridden?.line === l ? 90 : 26;
        const size =
          Math.min(Math.max(2.3, dot * 19), dot * most) *
          (1 + 0.3 * l.lit) *
          Math.min(1, 14 * t + 0.15, 14 * (1 - t) + 0.15);
        m.makeBasis(right, up, f).scale(side.setScalar(size)).setPosition(at);
        this.sheets!.setMatrixAt(n, m);
        const quiet = 1 - 0.86 * this.common.uHush.value * (1 - l.lit);
        const there = t <= l.drawn ? 1 : 0;
        seen.setX(n, there * quiet * this.show.value);
        if (there)
          this.spots.push({ line: l, id: Math.floor(l.gone) - k, at, size });
      }
    });
    state.needsUpdate = seen.needsUpdate = true;
    this.sheets.instanceMatrix.needsUpdate = true;
  }

  /** Where a route is. */
  at(link: Link, t: number) {
    const line = this.find(link);
    return line && new THREE.Vector3(...over(line.way, t));
  }

  /** Follows a plane: this one, or the next that sets off. */
  board(link: Link, id?: number) {
    const line = this.find(link);
    if (!line || this.after) return false;
    const part = line.gone % 1;
    if (id === undefined) {
      // One that has only just set off will do.
      if (part / line.planes > 0.12) line.gone = Math.floor(line.gone) + 1.001;
      id = Math.floor(line.gone);
    }
    // Time enough to look around, also when it is caught late.
    const left = line.long * (1 - share((line.gone - id) / line.planes));
    const speed = Math.max(4, Math.min(26, line.long / 5, left / 2.6));
    this.ridden = { line, id, speed };
    return true;
  }
  /** Where the plane that is followed has got to, and which way it is going. */
  get ride() {
    if (!this.ridden) return undefined;
    const { line, id } = this.ridden;
    const t = share((line.gone - id) / line.planes);
    const at = new THREE.Vector3(...over(line.way, t));
    const ahead = new THREE.Vector3(...over(line.way, Math.min(1, t + 0.03)));
    ahead.sub(new THREE.Vector3(...over(line.way, Math.max(0, t - 0.03))));
    return { t, at, ahead: ahead.normalize() };
  }
  land() {
    this.ridden = undefined;
  }

  /** The plane or the route that is drawn closest to a point of the page. */
  near(
    page: (
      x: number,
      y: number,
      z: number,
    ) => { x: number; y: number } | undefined,
    x: number,
    y: number,
    among?: (l: Link) => boolean,
  ) {
    type Found = { far: number; link: Link; at: THREE.Vector3; plane?: number };
    let best: Found | undefined;
    if (this.kind === "hint" || this.after) return best;
    for (const { line, id, at } of this.spots) {
      if (among && !among(line.link)) continue;
      const q = page(at.x, at.y, at.z);
      const far = q ? Math.hypot(q.x - x, q.y - y) : Infinity;
      if (far < 15 && (!best || far < best.far))
        best = { far, link: line.link, at, plane: id };
    }
    // A plane is what one means to catch, so it comes before the line under it.
    if (best) return { ...best, far: 0 };
    if (this.kind === "rest") return best;
    const parts = 28;
    for (const l of this.lines) {
      if (among && !among(l.link)) continue;
      let last: { x: number; y: number } | undefined;
      // Not close to the roofs, where they all come together.
      for (let i = 0; i <= parts; i++) {
        const p = over(l.way, 0.08 + (0.84 * i) / parts);
        const q = page(...p);
        if (q && last) {
          const [dx, dy] = [q.x - last.x, q.y - last.y];
          const k = share(
            ((x - last.x) * dx + (y - last.y) * dy) / (dx * dx + dy * dy || 1),
          );
          const far = Math.hypot(last.x + dx * k - x, last.y + dy * k - y);
          if (!best || far < best.far)
            best = { far, link: l.link, at: new THREE.Vector3(...p) };
        }
        last = q;
      }
    }
    return best;
  }

  dispose() {
    this.shape?.dispose();
    this.sheet.dispose();
    this.sheets?.dispose();
    this.paint.dispose();
    for (const m of this.meshes) (m.material as THREE.Material).dispose();
  }
}
