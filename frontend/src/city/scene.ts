// Draws the code city with three.js: a paper model by day, lit windows by night.
// It draws only when something moves, so a still city costs nothing.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Building, City, Role, Scene as Story } from "./model";
import { BARE, ROLES, mix } from "./paint";

export type Hit = { building: number; floor: number };
export type Insets = {
  left: number;
  right: number;
  top: number;
  bottom: number;
};
type Tone = "light" | "dark";

const LOOK = {
  light: {
    back: "#f5f1e8",
    ground: "#fbf8f1",
    step: "#e9e0cd",
    ink: "#1f2a37",
    soft: "#6a6455",
    brass: "#9a7434",
    sky: "#ffffff",
    below: "#d8ccb2",
    ambient: 1.5,
    sun: "#fff6e6",
    power: 1.75,
    shade: 0.2,
  },
  dark: {
    back: "#0e1218",
    ground: "#171d26",
    step: "#222a35",
    ink: "#ece5d6",
    soft: "#a69f8f",
    brass: "#c9a45c",
    sky: "#8ba4cc",
    below: "#0d1118",
    ambient: 1.9,
    sun: "#b9cbee",
    power: 2.3,
    shade: 0.5,
  },
};

/** Paper blocks with ink edges, a line for each floor and, by night, windows. */
function blockMaterial(shared: Record<string, { value: unknown }>) {
  const material = new THREE.MeshStandardMaterial({
    roughness: 0.92,
    metalness: 0,
  });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, shared);
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
        attribute vec4 aBlock; // width, height, depth, floors
        attribute vec3 aState; // glow, marked floor, seed
        varying vec3 vAt; varying vec3 vSide;
        varying vec4 vBlock; varying vec3 vState;`,
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        vAt = position; vSide = normal; vBlock = aBlock; vState = aState;`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform float uNight; uniform vec3 uInk; uniform vec3 uLamp; uniform vec3 uMark;
        varying vec3 vAt; varying vec3 vSide;
        varying vec4 vBlock; varying vec3 vState;
        float speck(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }`,
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        vec3 toEdge = vec3(
          (0.5 - abs(vAt.x)) * vBlock.x,
          (0.5 - abs(vAt.y - 0.5)) * vBlock.y,
          (0.5 - abs(vAt.z)) * vBlock.z);
        bool top = abs(vSide.y) > 0.5;
        float edge = top ? min(toEdge.x, toEdge.z)
          : min(abs(vSide.x) > 0.5 ? toEdge.z : toEdge.x, toEdge.y);
        float ink = 1.0 - smoothstep(0.0, max(fwidth(edge) * 1.3, 1e-4), edge);
        float lamp = 0.0; float marked = 0.0;
        if (!top && vBlock.w > 0.5) {
          float level = vAt.y * vBlock.w;
          float tall = vBlock.y / vBlock.w;
          float line = min(fract(level), 1.0 - fract(level)) * tall;
          float grain = max(fwidth(vAt.y * vBlock.y), 1e-4);
          float seen = smoothstep(2.5, 6.0, tall / grain);
          ink = max(ink, (1.0 - smoothstep(0.0, grain * 1.2, line)) * 0.5 * seen);
          float along = abs(vSide.x) > 0.5
            ? (vAt.z + 0.5) * vBlock.z : (vAt.x + 0.5) * vBlock.x;
          float wide = abs(vSide.x) > 0.5 ? vBlock.z : vBlock.x;
          float columns = max(1.0, floor(wide / clamp(tall * 1.1, 0.5, 2.2)));
          vec2 pane = vec2(along / wide * columns, level);
          vec2 inPane = abs(fract(pane) - 0.5);
          float glass = step(inPane.x, 0.27) * step(inPane.y, 0.25) * seen;
          float on = step(0.42, speck(floor(pane) + vState.z * 91.0));
          lamp = glass * on;
          diffuseColor.rgb *= 1.0 - glass * mix(0.09, 0.35, uNight);
          marked = step(abs(floor(level) - vState.y), 0.5) * step(-0.5, vState.y);
          // From far away the windows run together into a glow.
          lamp = mix(0.03 * (1.0 - smoothstep(1.5, 5.0, tall / grain)), lamp, seen);
        }
        diffuseColor.rgb = mix(diffuseColor.rgb, uMark, marked * 0.85);
        diffuseColor.rgb = mix(diffuseColor.rgb, uInk, ink * mix(0.34, 0.2, uNight));`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        totalEmissiveRadiance += uLamp * lamp * uNight * 0.95;
        totalEmissiveRadiance += diffuseColor.rgb * vState.x * mix(0.28, 0.75, uNight);
        totalEmissiveRadiance += uMark * marked * mix(0.25, 0.7, uNight);`,
      );
  };
  return material;
}

type Blocks = {
  mesh: THREE.InstancedMesh;
  /** Where each value is, and where it is going. */
  now: Float32Array;
  goal: Float32Array;
  state: THREE.InstancedBufferAttribute;
  block: THREE.InstancedBufferAttribute;
};
// Height share, red, green, blue, glow.
const PER = 5;

export class CityScene {
  onHover: (hit: Hit | undefined, x: number, y: number) => void = () => {};
  onPick: (hit: Hit | undefined, twice: boolean) => void = () => {};
  /** The user took hold of the camera, so it stopped turning by itself. */
  onStop: () => void = () => {};
  /** After each picture, for the names that lie over it. */
  onFrame: () => void = () => {};

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(30, 1, 4, 4000);
  private controls: OrbitControls;
  private sun = new THREE.DirectionalLight();
  private sky = new THREE.HemisphereLight();
  private shared = {
    uNight: { value: 0 },
    uInk: { value: new THREE.Color() },
    uLamp: { value: new THREE.Color("#ffc878") },
    uMark: { value: new THREE.Color() },
  };
  private town = new THREE.Group();
  private lines = new THREE.Group();
  private pin = new THREE.Group();
  private blocks?: Blocks;
  private silos?: Blocks;
  /** Which instance of which mesh stands for each building. */
  private slot: { set: "blocks" | "silos"; i: number }[] = [];
  private city?: City;
  private files: Building[] = [];
  private stores: Building[] = [];
  private title = "";
  private paint: string[] = [];
  private story: Story = { roles: new Map(), arcs: [] };
  private chosen?: Hit;
  private over = -1;
  private tone: Tone = "light";
  private insets: Insets = { left: 0, right: 0, top: 0, bottom: 0 };
  private size = { w: 1, h: 1 };
  private born = 0;
  private flight?: {
    from: THREE.Vector3;
    to: THREE.Vector3;
    look: THREE.Vector3;
    aim: THREE.Vector3;
    start: number;
    lasts: number;
  };
  private frame = 0;
  private gone = false;
  private wake = 0;
  private last = 0;
  /** The user chose this point of view: leave it when a panel opens. */
  moved = false;
  private turning: false | "round" | "sway" = false;
  private pointer?: { x: number; y: number };
  private pressed?: { x: number; y: number };
  private ray = new THREE.Raycaster();
  private clean: (() => void)[] = [];

  constructor(
    private host: HTMLElement,
    private still: boolean,
  ) {
    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "high-performance",
    });
    this.renderer = renderer;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.shadowMap.autoUpdate = false;
    const canvas = renderer.domElement;
    canvas.setAttribute("aria-hidden", "true");
    host.append(canvas);

    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(4096, 4096);
    this.sun.shadow.bias = -0.0006;
    this.sun.shadow.normalBias = 0.25;
    this.sun.shadow.radius = 5;
    const box = this.sun.shadow.camera;
    box.left = box.bottom = -115;
    box.right = box.top = 115;
    box.near = 10;
    box.far = 420;
    this.sun.position.set(-90, 150, 70);
    this.scene.add(this.sun, this.sun.target, this.sky);
    this.scene.add(this.town, this.lines, this.pin);

    const controls = new OrbitControls(this.camera, canvas);
    this.controls = controls;
    controls.enableDamping = !still;
    controls.dampingFactor = 0.08;
    controls.minDistance = 14;
    controls.maxDistance = 1500;
    controls.maxPolarAngle = 1.42;
    controls.zoomToCursor = true;
    controls.screenSpacePanning = false;
    controls.addEventListener("change", () => this.ask());
    controls.addEventListener("start", () => {
      this.flight = undefined;
      this.moved = true;
      this.turn(false);
      this.onStop();
    });

    const listen = <K extends keyof HTMLElementEventMap>(
      name: K,
      act: (e: HTMLElementEventMap[K]) => void,
    ) => {
      canvas.addEventListener(name, act);
      this.clean.push(() => canvas.removeEventListener(name, act));
    };
    listen("pointermove", (e) => {
      this.pointer = { x: e.offsetX, y: e.offsetY };
      this.ask();
    });
    listen("pointerleave", () => {
      this.pointer = undefined;
      this.ask();
    });
    listen(
      "pointerdown",
      (e) => (this.pressed = { x: e.offsetX, y: e.offsetY }),
    );
    listen("click", (e) => {
      const p = this.pressed;
      // The end of a drag is not a click.
      if (p && Math.hypot(p.x - e.offsetX, p.y - e.offsetY) > 5) return;
      this.onPick(this.at(e.offsetX, e.offsetY), e.detail > 1);
    });
    const watch = new ResizeObserver(() => this.resize());
    watch.observe(host);
    this.clean.push(() => watch.disconnect());
    this.resize();
    this.tint("light");
  }

  // ---- What is shown ----

  show(city: City, title: string, tone: Tone) {
    this.city = city;
    this.files = city.buildings.filter((b) => !b.store);
    this.stores = city.buildings.filter((b) => b.store);
    this.title = title;
    this.tone = tone;
    this.tint(tone);
    this.raise();
    this.renderer.shadowMap.needsUpdate = true;
    this.born = this.still ? -1e9 : performance.now();
    this.home(false);
    if (!this.still) {
      // Arrive from further off and higher up.
      const { position, look } = this.view();
      this.camera.position
        .copy(position)
        .sub(look)
        .multiplyScalar(1.5)
        .applyAxisAngle(new THREE.Vector3(0, 1, 0), -0.7)
        .add(look);
      this.fly(position, look, 1900);
    }
    this.ask(2600);
  }

  dress(paint: string[], story: Story, chosen: Hit | undefined, tone: Tone) {
    const moved =
      story !== this.story || chosen?.building !== this.chosen?.building;
    if (tone !== this.tone && this.city) {
      this.tone = tone;
      this.tint(tone);
      this.raise();
    }
    this.paint = paint;
    this.story = story;
    this.chosen = chosen;
    this.aim();
    if (moved) this.connect();
    this.point();
    this.ask(900);
  }

  setInsets(next: Insets) {
    const old = this.insets;
    if (
      old.left === next.left &&
      old.right === next.right &&
      old.top === next.top &&
      old.bottom === next.bottom
    )
      return;
    this.insets = next;
    this.shift();
    this.ask();
  }

  /** Looks at the buildings that matter now, or at the whole city. */
  frameOn(buildings: number[]) {
    const all = buildings
      .map((i) => this.city?.buildings[i])
      .filter((b): b is Building => !!b);
    if (!all.length) return this.home();
    const box = new THREE.Box3();
    for (const b of all) {
      box.expandByPoint(new THREE.Vector3(b.x - b.w / 2, b.y, b.z - b.d / 2));
      box.expandByPoint(
        new THREE.Vector3(b.x + b.w / 2, b.y + b.h, b.z + b.d / 2),
      );
    }
    // Some of the neighbourhood, so that it is clear where this is.
    const size = box.getSize(new THREE.Vector3());
    const more = Math.max(5, 24 - Math.max(size.x, size.z) / 2);
    box.expandByVector(new THREE.Vector3(more, 4, more));
    const from = this.camera.position.clone().sub(this.controls.target);
    from.normalize();
    // Never so flat that the front row hides the rest.
    from.y = Math.max(from.y, 0.6);
    const { position, look } = this.fit(from.normalize(), corners(box));
    this.fly(position, look);
  }

  home(smooth = true) {
    if (!this.city) return;
    const { position, look } = this.view();
    if (smooth) this.fly(position, look);
    else {
      this.camera.position.copy(position);
      this.controls.target.copy(look);
      this.controls.update();
    }
    this.ask();
  }

  above() {
    if (!this.city) return;
    const { position, look } = this.fit(
      new THREE.Vector3(0, 1, 0.02).normalize(),
      this.bounds(),
    );
    this.fly(position, look);
  }

  zoom(by: number) {
    const look = this.controls.target;
    this.fly(
      this.camera.position.clone().sub(look).multiplyScalar(by).add(look),
      look.clone(),
      350,
    );
  }

  /** All the way round, or gently to and fro. */
  turn(how: false | "round" | "sway") {
    this.turning = this.still ? false : how;
    this.controls.autoRotate = !!this.turning;
    this.controls.autoRotateSpeed = 0.45;
    this.ask();
  }

  /** Where the roof of a building is on the page, if it is in sight. */
  roof(i: number, lift = 0) {
    const b = this.city?.buildings[i];
    if (!b) return undefined;
    return this.onPage(b.x, b.y + b.h + lift, b.z);
  }

  dispose() {
    this.gone = true;
    cancelAnimationFrame(this.frame);
    this.clean.forEach((f) => f());
    this.controls.dispose();
    for (const g of [this.town, this.lines, this.pin]) this.empty(g);
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }

  // ---- Camera ----

  /** The corners of everything there is, with the name in front. */
  private bounds() {
    const city = this.city!;
    const box = new THREE.Box3(
      new THREE.Vector3(-city.width / 2 - 3, -2, -city.depth / 2 - 3),
      new THREE.Vector3(
        city.width / 2 + 3,
        2,
        city.depth / 2 + (this.title ? 15 : 3),
      ),
    );
    const points = corners(box);
    for (const b of city.buildings) {
      if (b.store) {
        points.push(new THREE.Vector3(b.x + b.w, b.y, b.z + b.d));
        points.push(new THREE.Vector3(b.x + b.w, b.y + b.h, b.z - b.d));
      } else if (b.h > 8)
        for (const x of [-b.w / 2, b.w / 2])
          for (const z of [-b.d / 2, b.d / 2])
            points.push(new THREE.Vector3(b.x + x, b.y + b.h + 2, b.z + z));
    }
    return points;
  }

  /** Where to stand, looking this way, for all the points to fill the free part
   *  of the page. */
  private fit(back: THREE.Vector3, points: THREE.Vector3[]) {
    this.moved = false;
    const { left, right, top, bottom } = this.insets;
    const w = Math.max(160, this.size.w - left - right) * 0.94,
      h = Math.max(160, this.size.h - top - bottom) * 0.92;
    const f =
      this.size.h / 2 / Math.tan(((this.camera.fov / 2) * Math.PI) / 180);
    const side = new THREE.Vector3(0, 1, 0).cross(back).normalize();
    const up = back.clone().cross(side);
    const look = new THREE.Box3()
      .setFromPoints(points)
      .getCenter(new THREE.Vector3());
    let away = 60;
    const p = new THREE.Vector3();
    for (let round = 0; round < 6; round++) {
      away = 24;
      for (const point of points) {
        p.copy(point).sub(look);
        const near = p.dot(back);
        away = Math.max(
          away,
          near + (Math.abs(p.dot(side)) * f * 2) / w,
          near + (Math.abs(p.dot(up)) * f * 2) / h,
        );
      }
      // What it looks like from there is rarely in the middle: move over.
      let [x0, x1, y0, y1] = [1e9, -1e9, 1e9, -1e9];
      for (const point of points) {
        p.copy(point).sub(look);
        const depth = away - p.dot(back);
        x0 = Math.min(x0, p.dot(side) / depth);
        x1 = Math.max(x1, p.dot(side) / depth);
        y0 = Math.min(y0, p.dot(up) / depth);
        y1 = Math.max(y1, p.dot(up) / depth);
      }
      look
        .addScaledVector(side, ((x0 + x1) / 2) * away)
        .addScaledVector(up, ((y0 + y1) / 2) * away);
    }
    return { position: look.clone().addScaledVector(back, away), look };
  }

  private view() {
    return this.fit(
      new THREE.Vector3(0.36, 0.7, 0.78).normalize(),
      this.bounds(),
    );
  }

  private fly(to: THREE.Vector3, aim: THREE.Vector3, lasts = 1000) {
    if (this.still) {
      this.camera.position.copy(to);
      this.controls.target.copy(aim);
      this.controls.update();
      this.ask();
      return;
    }
    this.flight = {
      from: this.camera.position.clone(),
      to,
      look: this.controls.target.clone(),
      aim,
      start: performance.now(),
      lasts,
    };
    this.ask(lasts + 100);
  }

  /** Panels cover part of the picture, so its middle moves to what is free. */
  private shift() {
    const { w, h } = this.size;
    const { left, right, top, bottom } = this.insets;
    this.camera.setViewOffset(
      w,
      h,
      (right - left) / 2,
      (bottom - top) / 2,
      w,
      h,
    );
  }

  private resize() {
    const w = Math.max(1, this.host.clientWidth),
      h = Math.max(1, this.host.clientHeight);
    this.size = { w, h };
    const many = (this.city?.buildings.length ?? 0) > 1500;
    this.renderer.setPixelRatio(
      Math.min(devicePixelRatio || 1, many ? 1.5 : 2),
    );
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.shift();
    this.camera.updateProjectionMatrix();
    this.ask();
  }

  private onPage(x: number, y: number, z: number) {
    const v = new THREE.Vector3(x, y, z).project(this.camera);
    if (v.z > 1) return undefined;
    return {
      x: ((v.x + 1) / 2) * this.size.w,
      y: ((1 - v.y) / 2) * this.size.h,
      depth: v.z,
    };
  }

  // ---- Building it ----

  private tint(tone: Tone) {
    const look = LOOK[tone];
    this.scene.background = new THREE.Color(look.back);
    this.scene.fog = new THREE.Fog(look.back, 1500, 3000);
    this.sky.color.set(look.sky);
    this.sky.groundColor.set(look.below);
    this.sky.intensity = look.ambient;
    this.sun.color.set(look.sun);
    this.sun.intensity = look.power;
    this.shared.uNight.value = tone === "dark" ? 1 : 0;
    this.shared.uInk.value.set(tone === "dark" ? "#dfe7f5" : look.ink);
    this.shared.uMark.value.set(ROLES.route[tone]);
  }

  private empty(group: THREE.Group) {
    group.traverse((o) => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const materials = Array.isArray(m.material) ? m.material : [m.material];
      for (const one of materials) {
        (one as THREE.MeshBasicMaterial | undefined)?.map?.dispose();
        one?.dispose();
      }
      if (o instanceof THREE.InstancedMesh) o.dispose();
    });
    group.clear();
  }

  private many(
    shape: THREE.BufferGeometry,
    count: number,
    block: (i: number) => [number, number, number, number],
  ): Blocks {
    const mesh = new THREE.InstancedMesh(
      shape,
      blockMaterial(this.shared),
      count,
    );
    const sizes = new Float32Array(count * 4),
      states = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      sizes.set(block(i), i * 4);
      states.set([0, -1, (i * 0.6180339) % 1], i * 3);
    }
    const size = new THREE.InstancedBufferAttribute(sizes, 4),
      state = new THREE.InstancedBufferAttribute(states, 3);
    shape.setAttribute("aBlock", size);
    shape.setAttribute("aState", state);
    mesh.instanceColor = new THREE.InstancedBufferAttribute(
      new Float32Array(count * 3).fill(1),
      3,
    );
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.frustumCulled = false;
    return {
      mesh,
      now: new Float32Array(count * PER),
      goal: new Float32Array(count * PER),
      state,
      block: size,
    };
  }

  private raise() {
    const city = this.city!;
    const look = LOOK[this.tone];
    const before = this.blocks?.now;
    this.empty(this.town);
    const cube = () => new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);

    // The table the model stands on, and the paper around it.
    const base = new THREE.Mesh(
      new THREE.BoxGeometry(city.width + 5, 2, city.depth + 5),
      new THREE.MeshStandardMaterial({ color: look.ground, roughness: 1 }),
    );
    base.position.y = -1;
    base.receiveShadow = base.castShadow = true;
    const rim = new THREE.Mesh(
      new THREE.BoxGeometry(city.width + 5.8, 0.5, city.depth + 5.8),
      new THREE.MeshStandardMaterial({ color: look.brass, roughness: 0.5 }),
    );
    rim.position.y = -1.9;
    const shade = new THREE.Mesh(
      new THREE.PlaneGeometry(1400, 1400).rotateX(-Math.PI / 2),
      new THREE.ShadowMaterial({ opacity: look.shade }),
    );
    shade.position.y = -2.15;
    shade.receiveShadow = true;
    this.town.add(base, rim, shade, this.graticule(look.brass));

    // Districts are low steps, one on the other.
    const steps = this.many(cube(), city.districts.length || 1, (i) => {
      const d = city.districts[i];
      return d ? [d.w, 0.55, d.d, 0] : [0.01, 0.01, 0.01, 0];
    });
    const m = new THREE.Matrix4(),
      colour = new THREE.Color();
    city.districts.forEach((d, i) => {
      m.makeScale(d.w, 0.55, d.d).setPosition(d.x, d.y - 1.1, d.z);
      steps.mesh.setMatrixAt(i, m);
      steps.mesh.setColorAt(
        i,
        colour.set(mix(look.ground, look.step, Math.min(1, d.depth * 0.34))),
      );
    });
    if (!city.districts.length) steps.mesh.visible = false;
    this.town.add(steps.mesh);

    // Files, and the data stores beside them.
    this.slot = [];
    const files: number[] = [],
      stores: number[] = [];
    city.buildings.forEach((b, i) => {
      const list = b.store ? stores : files;
      this.slot[i] = { set: b.store ? "silos" : "blocks", i: list.length };
      list.push(i);
    });
    const block = (list: number[]) => (i: number) => {
      const b = city.buildings[list[i]];
      return [b.w, b.h, b.d, b.store ? 0 : b.floors.length] as [
        number,
        number,
        number,
        number,
      ];
    };
    this.blocks = this.many(cube(), Math.max(1, files.length), (i) =>
      files.length ? block(files)(i) : [0.01, 0.01, 0.01, 0],
    );
    this.town.add(this.blocks.mesh);
    if (before?.length === this.blocks.now.length) this.blocks.now.set(before);
    this.silos = undefined;
    if (stores.length) {
      const round = new THREE.CylinderGeometry(0.5, 0.5, 1, 40).translate(
        0,
        0.5,
        0,
      );
      this.silos = this.many(round, stores.length, block(stores));
      this.town.add(this.silos.mesh);
      const xs = stores.map((i) => city.buildings[i].x),
        zs = stores.map((i) => city.buildings[i].z);
      const quay = new THREE.Mesh(
        new THREE.BoxGeometry(
          Math.max(...xs) - Math.min(...xs) + 10,
          1,
          Math.max(...zs) - Math.min(...zs) + 10,
        ),
        base.material,
      );
      quay.position.set(
        (Math.max(...xs) + Math.min(...xs)) / 2,
        -0.6,
        (Math.max(...zs) + Math.min(...zs)) / 2,
      );
      quay.receiveShadow = quay.castShadow = true;
      this.town.add(quay);
    }

    this.flags(look.brass);
    for (const d of city.districts)
      if (d.depth === 1 && d.w > 7) {
        const tall = Math.min(3.1, d.w / 7);
        this.write(d.name, tall, d.w * 0.94, look.soft, (w) => [
          d.x - d.w / 2 + w / 2 + 0.8,
          d.y - 0.52,
          d.z + d.d / 2 - tall * 0.66,
        ]);
      }
    this.write(this.title, 9, city.width * 0.8, look.ink, (w) => [
      -city.width / 2 + w / 2 - 2,
      -2.05,
      city.depth / 2 + 10,
    ]);
    this.aim();
    this.connect();
    this.point();
    this.resize();
    this.ask(1200);
  }

  /** Map lines on the paper, fading out with distance. */
  private graticule(brass: string) {
    const plane = new THREE.Mesh(
      new THREE.PlaneGeometry(900, 900).rotateX(-Math.PI / 2),
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        uniforms: { uColour: { value: new THREE.Color(brass) } },
        vertexShader:
          "varying vec2 vAt; void main() { vAt = position.xz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
        fragmentShader: `uniform vec3 uColour; varying vec2 vAt;
          float rule(float v, float every) {
            float d = abs(fract(v / every - 0.5) - 0.5) * every;
            return 1.0 - smoothstep(0.0, fwidth(v) * 1.2, d);
          }
          void main() {
            float line = max(rule(vAt.x, 30.0), rule(vAt.y, 30.0));
            float far = 1.0 - smoothstep(90.0, 330.0, length(vAt));
            gl_FragColor = vec4(uColour, line * far * 0.26);
          }`,
      }),
    );
    plane.position.y = -2.12;
    return plane;
  }

  /** Lettering that lies on the ground, as on a map. */
  private write(
    text: string,
    tall: number,
    most: number,
    colour: string,
    place: (width: number) => [number, number, number],
  ) {
    if (!text) return;
    const canvas = document.createElement("canvas");
    const pen = canvas.getContext("2d")!;
    const size = 96;
    const font = `700 ${size}px "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif`;
    pen.font = font;
    const wide = Math.ceil(pen.measureText(text).width) + 16;
    canvas.width = wide;
    canvas.height = Math.round(size * 1.3);
    pen.font = font;
    pen.fillStyle = colour;
    pen.textBaseline = "middle";
    pen.fillText(text, 8, canvas.height / 2);
    const map = new THREE.CanvasTexture(canvas);
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = 8;
    const h = Math.min(tall * 1.3, (most * canvas.height) / wide);
    const w = (h * wide) / canvas.height;
    const sheet = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({
        map,
        transparent: true,
        depthWrite: false,
      }),
    );
    sheet.position.set(...place(w));
    this.town.add(sheet);
  }

  /** A pennant on every file where work enters from outside. */
  private flags(brass: string) {
    const doors = this.city!.buildings.filter((b) => b.entries)
      .sort((a, b) => b.entries - a.entries)
      .slice(0, 60);
    if (!doors.length) return;
    const tall = 3.4;
    const cloth = new THREE.BufferGeometry();
    cloth.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(
        [0, tall, 0, 0, tall - 1.3, 0, 2, tall - 0.65, 0],
        3,
      ),
    );
    cloth.computeVertexNormals();
    const pole = new THREE.CylinderGeometry(0.07, 0.07, tall, 6).translate(
      0,
      tall / 2,
      0,
    );
    const material = new THREE.MeshBasicMaterial({
      color: brass,
      side: THREE.DoubleSide,
    });
    const m = new THREE.Matrix4();
    for (const shape of [cloth, pole]) {
      const mesh = new THREE.InstancedMesh(shape, material, doors.length);
      doors.forEach((b, i) =>
        mesh.setMatrixAt(i, m.makeTranslation(b.x, b.y + b.h, b.z)),
      );
      mesh.name = "flags";
      mesh.frustumCulled = false;
      this.town.add(mesh);
    }
  }

  // ---- Colours and parts ----

  /** Works out what every building should look like now. */
  private aim() {
    const city = this.city;
    if (!city) return;
    const tone = this.tone;
    const telling = this.story.roles.size > 0;
    const c = new THREE.Color();
    city.buildings.forEach((b, i) => {
      const set = this.slot[i] && this[this.slot[i].set];
      if (!set) return;
      const at = this.slot[i].i;
      const own = this.paint[i] ?? BARE[tone];
      const role = this.story.roles.get(i);
      const chosen = this.chosen?.building === i;
      let colour = own,
        glow = 0;
      if (role) {
        colour = ROLES[role][tone];
        glow = role === "changed" ? 1 : 0.45;
      } else if (telling)
        colour = mix(BARE[tone], own, tone === "dark" ? 0.16 : 0.12);
      if (chosen) {
        colour = role === "changed" ? colour : ROLES.route[tone];
        glow = 0.8;
      }
      if (this.over === i) glow += 0.35;
      c.set(colour);
      set.goal.set([1, c.r, c.g, c.b, glow], at * PER);
      const floor = this.chosen?.building === i ? this.chosen.floor : -1;
      // On a building in the marking colour, a marked floor would not show.
      set.state.setY(at, floor);
      if (floor >= 0 && role !== "changed") {
        c.set(mix(BARE[tone], ROLES.route[tone], 0.25));
        set.goal.set([1, c.r, c.g, c.b, 0.12], at * PER);
      }
    });
  }

  private connect() {
    this.empty(this.lines);
    const city = this.city;
    if (!city) return;
    this.story.arcs.forEach((arc, n) => {
      const a = city.buildings[arc.from],
        b = city.buildings[arc.to];
      const from = new THREE.Vector3(a.x, a.y + a.h, a.z),
        to = new THREE.Vector3(b.x, b.y + b.h, b.z);
      const far = from.distanceTo(to);
      const top = Math.max(from.y, to.y) + 4 + far * 0.28;
      const curve = new THREE.CubicBezierCurve3(
        from,
        from.clone().lerp(to, 0.2).setY(top),
        from.clone().lerp(to, 0.8).setY(top),
        to,
      );
      const thick = arc.role === "changed" ? 0.34 : 0.2;
      const mesh = new THREE.Mesh(
        new THREE.TubeGeometry(curve, 40, thick, 6),
        new THREE.ShaderMaterial({
          transparent: true,
          depthWrite: false,
          uniforms: {
            uColour: { value: new THREE.Color(ROLES[arc.role][this.tone]) },
            uTime: { value: 0 },
            uDrawn: { value: this.still ? 1 : 0 },
            uSeed: { value: (n * 0.618) % 1 },
          },
          vertexShader:
            "varying float vAlong; void main() { vAlong = uv.x; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
          fragmentShader: `uniform vec3 uColour; uniform float uTime, uDrawn, uSeed;
            varying float vAlong;
            void main() {
              if (vAlong > uDrawn) discard;
              float p = fract(vAlong * 1.5 - uTime * 0.45 - uSeed);
              gl_FragColor = vec4(uColour, mix(0.42, 1.0, smoothstep(0.72, 1.0, p)));
              #include <colorspace_fragment>
            }`,
        }),
      );
      mesh.userData.delay = Math.min(900, n * 45);
      mesh.renderOrder = 2;
      this.lines.add(mesh);
    });
    this.lines.userData.start = performance.now();
  }

  /** A brass pin over the building that is selected. */
  private point() {
    this.empty(this.pin);
    const b = this.city?.buildings[this.chosen?.building ?? -1];
    this.pin.visible = !!b;
    if (!b) return;
    const material = new THREE.MeshStandardMaterial({
      color: LOOK[this.tone].brass,
      roughness: 0.35,
      emissive: LOOK[this.tone].brass,
      emissiveIntensity: this.tone === "dark" ? 0.5 : 0.1,
    });
    const head = new THREE.Mesh(
      new THREE.SphereGeometry(1.5, 24, 16),
      material,
    );
    head.position.y = 4.4;
    const tip = new THREE.Mesh(
      new THREE.ConeGeometry(1.08, 3.5, 24).rotateX(Math.PI),
      material,
    );
    tip.position.y = 1.95;
    this.pin.add(head, tip);
    this.pin.position.set(b.x, b.y + b.h + 0.4, b.z);
    this.pin.userData.y = this.pin.position.y;
  }

  // ---- Pointing ----

  private at(x: number, y: number): Hit | undefined {
    const { w, h } = this.size;
    this.ray.setFromCamera(
      new THREE.Vector2((x / w) * 2 - 1, 1 - (y / h) * 2),
      this.camera,
    );
    let best: { distance: number; hit: Hit } | undefined;
    for (const name of ["blocks", "silos"] as const) {
      const set = this[name];
      if (!set) continue;
      const [first] = this.ray.intersectObject(set.mesh, false);
      if (!first || (best && best.distance < first.distance)) continue;
      const building = this.slot.findIndex(
        (s) => s.set === name && s.i === first.instanceId,
      );
      const b = this.city!.buildings[building];
      if (!b) continue;
      const share = (first.point.y - b.y) / b.h;
      best = {
        distance: first.distance,
        hit: {
          building,
          floor: b.floors.length
            ? Math.max(
                0,
                Math.min(
                  b.floors.length - 1,
                  Math.floor(share * b.floors.length),
                ),
              )
            : -1,
        },
      };
    }
    return best?.hit;
  }

  // ---- Drawing ----

  /** Keep drawing for this long. */
  private ask(lasts = 0) {
    if (this.gone) return;
    this.wake = Math.max(this.wake, performance.now() + lasts);
    if (!this.frame) {
      this.last = performance.now();
      this.frame = requestAnimationFrame(this.draw);
    }
  }

  private settle(
    set: Blocks | undefined,
    list: Building[],
    step: number,
    now: number,
  ) {
    if (!set) return false;
    const { now: v, goal, mesh, state } = set;
    const m = new THREE.Matrix4();
    let moving = false,
      grew = false;
    for (let i = 0; i < list.length; i++) {
      const at = i * PER,
        b = list[i];
      // The city rises from its middle outwards.
      const wait = 250 + Math.hypot(b.x, b.z) * 9;
      const up = now - this.born > wait ? 1 : 0;
      for (let k = 0; k < PER; k++) {
        const to = k ? goal[at + k] : up;
        const gap = to - v[at + k];
        if (Math.abs(gap) < 0.002) {
          if (gap) {
            v[at + k] = to;
            if (!k) grew = true;
          }
          continue;
        }
        moving = true;
        v[at + k] += gap * (k ? step : step * 0.75);
        if (!k) grew = true;
      }
      if (!up) moving = true;
      mesh.setMatrixAt(
        i,
        m
          .makeScale(b.w, Math.max(0.001, b.h * v[at]), b.d)
          .setPosition(b.x, b.y, b.z),
      );
      mesh.instanceColor!.setXYZ(i, v[at + 1], v[at + 2], v[at + 3]);
      state.setX(i, v[at + 4]);
    }
    state.needsUpdate = true;
    mesh.instanceColor!.needsUpdate = true;
    if (grew) {
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
      this.renderer.shadowMap.needsUpdate = true;
    }
    return moving;
  }

  private draw = () => {
    this.frame = 0;
    const now = performance.now();
    const passed = Math.min(80, now - this.last);
    this.last = now;
    if (!this.city) return;

    if (this.flight) {
      const f = this.flight;
      const t = Math.min(1, (now - f.start) / f.lasts);
      const ease = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      this.camera.position.lerpVectors(f.from, f.to, ease);
      this.controls.target.lerpVectors(f.look, f.aim, ease);
      if (t === 1) this.flight = undefined;
    }
    if (this.turning === "sway")
      this.controls.autoRotateSpeed = 0.5 * Math.cos((now - this.born) / 7000);
    this.controls.update(passed / 1000);

    if (this.pointer && !this.flight) {
      const hit = this.at(this.pointer.x, this.pointer.y);
      const over = hit?.building ?? -1;
      if (over !== this.over) {
        this.over = over;
        this.renderer.domElement.style.cursor = over < 0 ? "" : "pointer";
        this.aim();
        this.wake = Math.max(this.wake, now + 400);
      }
      this.onHover(hit, this.pointer.x, this.pointer.y);
    } else if (this.over >= 0) {
      this.over = -1;
      this.aim();
      this.wake = Math.max(this.wake, now + 400);
      this.onHover(undefined, 0, 0);
    }

    const step = this.still ? 1 : 1 - Math.exp(-passed / 130);
    const a = this.settle(this.blocks, this.files, step, now),
      b = this.settle(this.silos, this.stores, step, now);
    const risen = this.still || now - this.born > 1500;
    for (const o of this.town.children)
      if (o.name === "flags") o.visible = risen;

    const begun = this.lines.userData.start ?? 0;
    for (const o of this.lines.children) {
      const u = ((o as THREE.Mesh).material as THREE.ShaderMaterial).uniforms;
      const age = now - begun - o.userData.delay;
      u.uTime.value = this.still ? 0 : now / 1000;
      u.uDrawn.value = this.still ? 1 : Math.max(0, Math.min(1, age / 700));
    }
    if (this.pin.visible && !this.still)
      this.pin.position.y = this.pin.userData.y + Math.sin(now / 420) * 0.5;

    this.renderer.render(this.scene, this.camera);
    this.onFrame();
    const alive =
      !this.still && (this.lines.children.length > 0 || this.pin.visible);
    // Moving the camera has already asked for the next picture: a second request
    // would double the work with every frame.
    if (
      !this.frame &&
      (a || b || this.flight || this.turning || alive || now < this.wake)
    )
      this.frame = requestAnimationFrame(this.draw);
  };
}

function corners({ min, max }: THREE.Box3) {
  return [min.x, max.x].flatMap((x) =>
    [min.y, max.y].flatMap((y) =>
      [min.z, max.z].map((z) => new THREE.Vector3(x, y, z)),
    ),
  );
}
