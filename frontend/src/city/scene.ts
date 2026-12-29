// Draws the code city with three.js: a paper model by day, lit windows by night.
// It draws only when something moves, so a still city costs nothing.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Flights, over, rise, type Point, type Route } from "./flights";
import {
  around,
  gather,
  type Arc,
  type Building,
  type City,
  type Group,
  type Role,
  type Scene as Story,
} from "./model";
import { furnish, paving, plan, planted } from "./ground";
import { BARE, ROLES, mix } from "./paint";
import { Path, type Common, type Link } from "./paths";
import { People, type Troop } from "./people";
import { Walks, along, back, quay, type Walk } from "./walks";

export type Hit = { building: number; floor: number };
/** What the pointer is on besides a building: a district, or a link between two
 *  buildings, by its path, by someone who walks there, or overhead. */
export type Under = {
  district?: number;
  link?: Link;
  overhead?: boolean;
  /** Which plane it is, of all that ever set off on this link. */
  plane?: number;
  /** The sign of a group of links. */
  group?: Group;
};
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

/** Paper blocks with ink edges. Those with floors get windows, doors and a roof. */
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
        uniform float uTelling;
        varying vec3 vAt; varying vec3 vSide;
        varying vec4 vBlock; varying vec3 vState;
        float speck(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
        // One inside a shape and zero outside, with an edge one pixel wide.
        float fill(float inside, float pixel) {
          return clamp(inside / pixel + 0.5, 0.0, 1.0);
        }`,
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
        float marked = 0.0;
        vec3 light = vec3(0.0);
        // Those a story leaves out keep their windows, but quietly.
        float loud = 1.0 - 0.72 * uTelling * (1.0 - smoothstep(0.0, 0.08, vState.x));
        vec3 wall = diffuseColor.rgb;
        if (top && vBlock.w > 0.5) {
          // A parapet around a flat roof.
          float band = min(0.3, 0.07 * min(vBlock.x, vBlock.z));
          float inner = fill(edge - band, max(fwidth(edge), 1e-4));
          wall *= mix(1.07, 0.88, inner);
        }
        if (!top && vBlock.w > 0.5) {
          float tall = vBlock.y / vBlock.w;
          float y = vAt.y * vBlock.y;
          float level = vAt.y * vBlock.w;
          float wide = abs(vSide.x) > 0.5 ? vBlock.z : vBlock.x;
          float along = (abs(vSide.x) > 0.5 ? vAt.z : vAt.x) * wide;
          float pixel = max(fwidth(y), 1e-4);
          float side = max(fwidth(along), 1e-4);
          float seen = smoothstep(2.5, 6.0, tall / pixel);
          float near = smoothstep(9.0, 20.0, tall / pixel);

          // Darker at the street, a plinth below and a cornice above.
          wall *= mix(0.84, 1.0, smoothstep(0.0, min(vBlock.y, tall * 2.0), y));
          float cornice = min(tall * 0.16, 0.3);
          wall *= 1.0 + 0.13 * fill(y - (vBlock.y - cornice), pixel) * seen;
          wall *= 1.0 - 0.2 * fill(tall * 0.1 - y, pixel) * seen;
          float line = min(fract(level), 1.0 - fract(level)) * tall;
          ink = max(ink, (1.0 - smoothstep(0.0, pixel * 1.2, line)) * 0.4 * seen);

          // Three ways to build: pairs of windows, long bands, or tall and narrow.
          float style = floor(fract(vState.z * 7.31) * 3.0);
          float bay = clamp(tall * (style < 0.5 ? 1.15 : style < 1.5 ? 2.1 : 0.72), 0.42, 2.8);
          float columns = max(1.0, floor((wide - tall * 0.2) / bay));
          vec2 room = vec2(wide / columns, tall);
          vec2 pane = vec2((along / wide + 0.5) * columns, level);
          vec2 at = fract(pane) - 0.5;
          vec2 size = style < 0.5 ? vec2(0.3, 0.27) : style < 1.5 ? vec2(0.43, 0.22) : vec2(0.27, 0.36);
          vec2 depth = (size - abs(at)) * room;
          float deep = min(depth.x, depth.y);
          float soft = max(pixel, side);
          float hole = fill(deep, soft);
          float frame = min(0.055 * tall, 0.09);
          float glass = fill(deep - frame, soft);
          if (style < 1.5) {
            float post = style < 0.5 ? abs(at.x) : abs(abs(at.x) - 0.145);
            glass *= mix(1.0, fill(post * room.x - frame * 0.4, soft), near);
          }

          // A door in the middle of each side.
          float half_ = min(wide * 0.17, tall * 0.3);
          float high = tall * 0.74;
          float porch = fill(half_ * 1.9 - abs(along), side) * fill(tall * 0.98 - y, pixel);
          hole *= 1.0 - porch; glass *= 1.0 - porch;
          float door = fill(half_ - abs(along), side) * fill(high - y, pixel) * seen;
          float jamb = fill(half_ + frame * 1.4 - abs(along), side)
            * fill(high + frame * 1.4 - y, pixel) * seen * (1.0 - door);
          float roof = fill(half_ * 1.75 - abs(along), side)
            * fill(y - high - frame * 1.4, pixel) * fill(high + tall * 0.17 - y, pixel) * seen;

          vec2 who = floor(pane) + vState.z * 91.0;
          float dice = speck(who);
          // By day glass mirrors the sky, by night somebody is still at work.
          float shine = clamp(at.y + 0.5 + (at.x - 0.2) * 0.35, 0.0, 1.0);
          vec3 day = mix(vec3(0.20, 0.33, 0.43), vec3(0.66, 0.79, 0.86), shine * (0.75 + 0.25 * dice));
          vec3 pit = mix(wall * 0.3, vec3(0.03, 0.05, 0.09), 0.6);
          vec3 inside_ = mix(mix(wall, day, 0.78), pit, uNight);
          vec3 casing = mix(wall * 1.22 + 0.05, wall * 0.62, uNight);
          float shown = seen * loud;
          wall = mix(wall, casing, hole * shown);
          wall = mix(wall, inside_, glass * shown);
          wall = mix(wall, casing, jamb * loud);
          wall = mix(wall, mix(vec3(0.30, 0.17, 0.10), vec3(0.42, 0.24, 0.10), uNight), door * loud);
          wall *= 1.0 - 0.45 * door * near * (1.0 - fill(abs(along) - frame * 0.25, side));
          wall = mix(wall, uMark, roof * 0.8 * loud);

          float on = step(0.4, dice);
          // Some have drawn the blinds half way.
          float blind = mix(1.0, 0.45, step(0.72, speck(who + 3.7)) * step(0.02, at.y));
          vec3 bulb = mix(uLamp, vec3(0.72, 0.84, 1.0), step(0.88, speck(who + 9.1)));
          light = bulb * glass * on * blind * (0.62 + 0.5 * speck(who + 5.3)) * seen;
          light += uLamp * door * 0.55;
          // From far away the windows run together into a glow.
          light = mix(uLamp * 0.16 * (1.0 - smoothstep(1.5, 5.0, tall / pixel)) + light, light, seen);
          light *= loud;

          marked = step(abs(floor(level) - vState.y), 0.5) * step(-0.5, vState.y);
        }
        diffuseColor.rgb = mix(wall, uMark, marked * 0.85);
        diffuseColor.rgb = mix(diffuseColor.rgb, uInk, ink * mix(0.34, 0.2, uNight));`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        totalEmissiveRadiance += light * uNight * 1.05;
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

/** A line that is drawn: a link of the story, or a folder's strongest one that stands
 *  for all links to that folder. */
type Line = { arc: Arc; group?: Group; real: Arc };
/** The most links that are drawn of a folder that was opened. The strongest come first,
 *  and the list beside the city has the others. */
export const MOST_LINES = 8;

export class CityScene {
  onHover: (hit: Hit | undefined, x: number, y: number, under: Under) => void =
    () => {};
  onPick: (hit: Hit | undefined, twice: boolean, under: Under) => void =
    () => {};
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
    uTelling: { value: 0 },
    // The district under the pointer, and the one that is open: x, z, width, depth.
    uOver: { value: new THREE.Vector4() },
    uInside: { value: new THREE.Vector4() },
  };
  private town = new THREE.Group();
  /** The links of the story, as paths on the ground. */
  private trails = new THREE.Group();
  private paths: Path[] = [];
  private common: Common = {
    uTime: { value: 0 },
    uPixel: { value: 0.002 },
    uSpan: { value: 0.2 },
    uHush: { value: 0 },
  };
  /** The same links overhead, flown by paper planes. */
  private flights: Flights;
  /** Links that lead to the same folder, the one whose sign is pointed at, and the
   *  one that was opened. */
  private groups: Group[] = [];
  /** What is drawn of the story, overhead and on the ground. */
  private shown: Line[] = [];
  private aimed?: string;
  private open?: string;
  /** The building whose links are hinted at, and those at their other ends. */
  private sketched = -1;
  private wanted = { building: -1, since: 0 };
  private ends = new Set<number>();
  /** The link whose number is pointed at, which lies over the picture. */
  private touched?: Link;
  /** People and planes are out, also when nothing is told. */
  private lively = true;
  private lookedAt = 0;
  /** The link whose card is open, and a building that a list points at. */
  private held?: Link;
  private toward = -1;
  /** The camera goes along a path, or along a link overhead. */
  private trip?: {
    link: Link;
    long: number;
    start: number;
    speed: number;
    path?: Path;
  };
  private pin = new THREE.Group();
  private walks?: Walks;
  /** The people of the story, and those who are only out and about. */
  private crowd = new People(this.shared);
  private passers = new People(this.shared);
  /** Work for later pictures, one piece for each, so that none comes late. */
  private todo: (() => void)[] = [];
  private errands: (() => void)[] = [];
  private busy = true;
  /** Nothing about the buildings changes, so there is nothing to work out. */
  private calm = false;
  private looked = true;
  /** Everybody stands where they should, when nobody is moving. */
  private placed = false;
  private reached = Infinity;
  private link?: Link;
  private district = -1;
  private steps?: THREE.InstancedMesh;
  private sheet?: THREE.Texture;
  /** How tall a person is in this city. */
  private tall = 1;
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
  /** How much more the card of a link covers on the left. The picture does not move
   *  for it, but what is brought into view next is put beside it. */
  beside = 0;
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
  /** Only the people move, for whom every second picture will do. */
  private idle = false;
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

  /** When it was paused, and how much time went by while it was, before. */
  private stopped?: number;
  private missed = 0;
  /** What share of the points is drawn. A slow computer gets fewer. */
  private sharp = 1;
  private pace = { spent: 0, frames: 0 };
  private opened = 0;

  /** `still`: nothing moves by itself. `steady`: the camera does not travel, it is
   *  simply there. */
  constructor(
    private host: HTMLElement,
    private still: boolean,
    private steady: boolean,
  ) {
    if (still) this.stopped = 0;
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
    this.flights = new Flights(this.common, this.shared.uNight, still);
    this.scene.add(this.town, this.trails, this.flights.group, this.pin);
    this.scene.add(this.passers.group, this.crowd.group);

    const controls = new OrbitControls(this.camera, canvas);
    this.controls = controls;
    controls.enableDamping = !steady;
    controls.dampingFactor = 0.08;
    controls.minDistance = 14;
    controls.maxDistance = 1500;
    controls.maxPolarAngle = 1.42;
    controls.zoomToCursor = true;
    controls.screenSpacePanning = false;
    controls.addEventListener("change", () => {
      this.looked = false;
      this.ask();
    });
    controls.addEventListener("start", () => {
      this.flight = this.trip = undefined;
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
      this.looked = false;
      this.ask();
    });
    listen("pointerleave", () => {
      this.pointer = undefined;
      this.looked = false;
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
      const hit = this.at(e.offsetX, e.offsetY);
      this.onPick(hit, e.detail > 1, this.under(hit, e.offsetX, e.offsetY));
    });
    // Some laptops take the graphics away while they sleep, and give them back empty.
    const again = () => {
      renderer.shadowMap.needsUpdate = true;
      this.ask(300);
    };
    canvas.addEventListener("webglcontextrestored", again);
    this.clean.push(() =>
      canvas.removeEventListener("webglcontextrestored", again),
    );
    const watch = new ResizeObserver(() => this.resize());
    watch.observe(host);
    this.clean.push(() => watch.disconnect());
    this.resize();
    this.tint("light");
  }

  // ---- What is shown ----

  /** Pauses the city or lets it go on, from where it stood. */
  motion(still: boolean, steady: boolean) {
    const now = performance.now();
    if (still && this.stopped === undefined) this.stopped = now;
    if (!still && this.stopped !== undefined) {
      this.missed += now - this.stopped;
      this.stopped = undefined;
    }
    this.still = this.flights.still = still;
    this.steady = steady;
    this.controls.enableDamping = !steady;
    if (still) this.turn(false);
    // A way that is half drawn is drawn to its end.
    this.ask(2500);
  }
  /** The time in the city, for all that moves in it. */
  private clock(now = performance.now()) {
    return (this.stopped ?? now) - this.missed;
  }

  show(city: City, title: string, tone: Tone) {
    this.city = city;
    // What was told about the last city has no meaning in this one.
    this.story = { roles: new Map(), arcs: [] };
    this.chosen = this.held = undefined;
    this.over = this.district = this.toward = -1;
    this.link = this.touched = undefined;
    this.shared.uOver.value.set(0, 0, 0, 0);
    this.route();
    this.files = city.buildings.filter((b) => !b.store);
    this.stores = city.buildings.filter((b) => b.store);
    this.title = title;
    this.tone = tone;
    this.walks = new Walks(city);
    const plot = Math.sqrt(
      (city.width * city.depth) / Math.max(4, this.files.length),
    );
    this.tall = Math.min(2, Math.max(0.8, plot * 0.2));
    this.tint(tone);
    this.raise();
    this.stroll();
    this.renderer.shadowMap.needsUpdate = true;
    const there = this.still || this.steady;
    this.opened = performance.now();
    this.born = there ? -1e9 : this.opened;
    this.home(false);
    if (!there) {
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
      this.stroll();
    }
    this.paint = paint;
    this.story = story;
    this.chosen = chosen;
    this.aim();
    if (moved) this.route();
    this.point();
    this.ask(900);
  }

  /** For a page that lies over the city and passes on where the pointer is. */
  pointAt(p: { x: number; y: number } | undefined) {
    if (!p && !this.pointer) return;
    this.pointer = p;
    this.looked = false;
    this.ask();
  }
  pickAt(x: number, y: number) {
    const hit = this.at(x, y);
    this.onPick(hit, false, this.under(hit, x, y));
  }
  get cursor() {
    return this.renderer.domElement.style.cursor;
  }
  /** Turns the city as far as a pointer was dragged over that page. */
  drag(x: number, y: number) {
    this.flight = this.trip = undefined;
    this.moved = true;
    if (this.turning) {
      this.turn(false);
      this.onStop();
    }
    const { target, maxPolarAngle } = this.controls;
    const from = new THREE.Spherical().setFromVector3(
      this.camera.position.clone().sub(target),
    );
    const by = (2 * Math.PI) / this.size.h;
    from.theta -= x * by;
    from.phi = Math.max(0.05, Math.min(maxPolarAngle, from.phi - y * by));
    this.camera.position.setFromSpherical(from).add(target);
    this.controls.update();
    this.ask();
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

  /** Looks at the buildings that matter now, or at the whole city. After a flight
   *  along a link it looks from aside, to see the whole of it. */
  frameOn(buildings: number[], aside = 0) {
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
    from.normalize().applyAxisAngle(new THREE.Vector3(0, 1, 0), aside);
    // Never so flat that the front row hides the rest.
    from.y = Math.max(from.y, 0.6);
    const among = new Set(all);
    const tops = this.flights.list
      .filter(
        ({ link }) =>
          among.has(this.city!.buildings[link.from]) &&
          among.has(this.city!.buildings[link.to]),
      )
      .map(({ link }) => this.flights.at(link, 0.5)!);
    const { position, look } = this.fit(from.normalize(), [
      ...corners(box),
      ...tops,
    ]);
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

  /** All the way round, when somebody asks for it, or gently to and fro. */
  turn(how: false | "round" | "sway") {
    const rests = how === "sway" && (this.still || this.steady);
    this.turning = rests ? false : how;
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
    for (const g of [this.town, this.trails, this.pin]) this.empty(g);
    this.flights.dispose();
    this.sheet?.dispose();
    this.crowd.dispose();
    this.passers.dispose();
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
    const free = this.size.w - left - right;
    const card = free - this.beside > 320 ? this.beside : 0;
    const w = Math.max(160, free - card) * 0.94,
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
    look.addScaledVector(side, (-card / 2 / f) * away);
    return { position: look.clone().addScaledVector(back, away), look };
  }

  private view() {
    return this.fit(
      new THREE.Vector3(0.36, 0.7, 0.78).normalize(),
      this.bounds(),
    );
  }

  private fly(to: THREE.Vector3, aim: THREE.Vector3, lasts = 1000) {
    if (this.steady) {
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
      Math.min(devicePixelRatio || 1, many ? 1.5 : 2) * this.sharp,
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
    this.shared.uMark.value.set(this.mark());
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
    const places = furnish(city, this.walks!, this.tall);
    const sheet = plan(
      city,
      this.tone,
      look,
      places.lamps,
      Math.min(4096, this.renderer.capabilities.maxTextureSize),
    );
    this.sheet?.dispose();
    this.sheet = sheet.map;
    const paved = paving(sheet, this.shared, look.step);
    // The harbour is outside the picture.
    const plain = new THREE.MeshStandardMaterial({
      color: look.ground,
      roughness: 1,
    });

    // The table the model stands on, and the paper around it.
    const base = new THREE.Mesh(
      new THREE.BoxGeometry(city.width + 5, 2, city.depth + 5),
      paved,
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
    const steps = new THREE.InstancedMesh(
      cube(),
      paved,
      city.districts.length || 1,
    );
    const m = new THREE.Matrix4();
    city.districts.forEach((d, i) => {
      m.makeScale(d.w, 0.55, d.d).setPosition(d.x, d.y - 0.55, d.z);
      steps.setMatrixAt(i, m);
    });
    steps.castShadow = steps.receiveShadow = true;
    steps.frustumCulled = false;
    steps.visible = !!city.districts.length;
    steps.computeBoundingSphere();
    this.steps = steps;
    this.town.add(steps, ...planted(places, this.tone), ...this.roofs());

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
      for (const [n, b] of quay(city).entries()) {
        const part = new THREE.Mesh(
          new THREE.BoxGeometry(b.w, n ? 0.4 : 1, b.d),
          plain,
        );
        part.position.set(b.x, n ? -0.2 : -0.5, b.z);
        part.receiveShadow = part.castShadow = true;
        this.town.add(part);
      }
    }

    this.flags(look.brass);
    for (const d of city.districts)
      if (d.depth === 1 && d.w > 7) {
        const tall = Math.min(3.1, d.w / 7);
        this.write(d.name, tall, d.w * 0.94, look.soft, (w) => [
          d.x - d.w / 2 + w / 2 + 0.8,
          d.y + 0.04,
          d.z + d.d / 2 - tall * 0.66,
        ]);
      }
    this.write(this.title, 9, city.width * 0.8, look.ink, (w) => [
      -city.width / 2 + w / 2 - 2,
      -2.05,
      city.depth / 2 + 10,
    ]);
    this.aim();
    this.route();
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

  /** What stands on the roofs: stair heads, vents and tanks. */
  private roofs() {
    const spots: [number, number, number, number, number, number][] = [];
    for (const [k, b] of this.files.entries()) {
      const small = Math.min(b.w, b.d);
      if (b.floors.length < 2 || small < 1.1 || spots.length > 1500) continue;
      const luck = (k * 0.6180339) % 1;
      const s = Math.min(2.6, small * 0.24);
      const high = Math.min(1.6, s * 0.6);
      spots.push([
        b.x - b.w * 0.24,
        b.y + b.h,
        b.z - b.d * (luck > 0.5 ? 0.22 : -0.2),
        s * 1.25,
        high,
        s,
      ]);
      if (luck > 0.35)
        spots.push([
          b.x + b.w * 0.24,
          b.y + b.h,
          b.z + b.d * (luck - 0.6) * 0.5,
          s * 0.7,
          high * 0.55,
          s * 0.7,
        ]);
    }
    if (!spots.length) return [];
    const mesh = new THREE.InstancedMesh(
      new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0),
      new THREE.MeshStandardMaterial({
        color: this.tone === "dark" ? "#46505f" : "#d8d1c0",
        roughness: 0.9,
      }),
      spots.length,
    );
    const m = new THREE.Matrix4();
    spots.forEach(([x, y, z, w, h, d], i) =>
      mesh.setMatrixAt(i, m.makeScale(w, h, d).setPosition(x, y, z)),
    );
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.frustumCulled = false;
    mesh.name = "after";
    return [mesh];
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
      mesh.name = "after";
      mesh.frustumCulled = false;
      this.town.add(mesh);
    }
  }

  // ---- Colours and parts ----

  /** The colour of what is selected: its own beside what uses it and what it uses. */
  private mark() {
    const own = this.story.roles.get(this.chosen?.building ?? -1) === "own";
    return ROLES[own ? "own" : "route"][this.tone];
  }

  /** Works out what every building should look like now. */
  private aim() {
    const city = this.city;
    if (!city) return;
    this.calm = false;
    const tone = this.tone;
    const telling = this.story.roles.size > 0;
    const aimed = this.groups.find((g) => g.key === this.aimed);
    const c = new THREE.Color();
    const mark = this.mark();
    this.shared.uMark.value.set(mark);
    city.buildings.forEach((b, i) => {
      const set = this.slot[i] && this[this.slot[i].set];
      if (!set) return;
      const at = this.slot[i].i;
      const own = this.paint[i] ?? BARE[tone];
      const role = this.quiet(i) ? undefined : this.story.roles.get(i);
      const chosen = this.chosen?.building === i;
      let colour = own,
        glow = 0;
      if (role === "home") glow = 0.1;
      else if (role) {
        colour = ROLES[role][tone];
        glow = role === "changed" ? 1 : 0.45;
      } else if (telling)
        colour = mix(BARE[tone], own, tone === "dark" ? 0.16 : 0.12);
      if (chosen) {
        colour = role === "changed" ? colour : mark;
        // White shines enough by itself.
        glow = role === "own" && tone === "dark" ? 0.3 : 0.8;
      }
      if (this.over === i) glow += 0.35;
      const link = this.link ?? this.held;
      if (link?.from === i || link?.to === i) glow += 0.3;
      if (this.ends.has(i) || aimed?.members.includes(i)) glow += 0.3;
      c.set(colour);
      set.goal.set([1, c.r, c.g, c.b, glow], at * PER);
      const floor = this.chosen?.building === i ? this.chosen.floor : -1;
      // On a building in the marking colour, a marked floor would not show.
      set.state.setY(at, floor);
      if (floor >= 0 && role !== "changed") {
        c.set(mix(BARE[tone], mark, 0.25));
        set.goal.set([1, c.r, c.g, c.b, 0.12], at * PER);
      }
    });
  }

  /** Sends people along every link of the story, and marks their way. */
  private route() {
    this.trip = this.held = undefined;
    this.toward = -1;
    this.groups = [];
    this.open = this.aimed = undefined;
    this.sketched = -1;
    this.ends.clear();
    this.base();
    this.passers.group.visible = !this.story.roles.size;
    this.shared.uTelling.value = this.story.roles.size ? 1 : 0;
    this.pave();
  }

  /** Lays the paths of what is drawn, and sends a few people along them. */
  private pave() {
    this.empty(this.trails);
    this.paths = [];
    this.crowd.clear();
    this.placed = false;
    this.todo = [];
    const { from } = this.story;
    if (!this.city || !this.walks) return;
    // People leave from what was clicked, whichever way the link points, and
    // come back. Their colour says which way that is.
    const trips = this.shown.map(({ real, arc }) => {
      const { from: a, to: b, role } = real;
      const { count = 1 } = arc;
      const about = { from: a, to: b };
      return from?.has(b) && !from.has(a)
        ? { start: b, end: a, role, about, count }
        : { start: a, end: b, role, about, count };
    });
    let left = trips;
    // Finding the ways from one building to all others costs as much as to one,
    // so the building with the most trips goes first.
    while (left.length && this.todo.length < 30) {
      const ends = new Map<number, number>();
      for (const t of left)
        for (const i of [t.start, t.end]) ends.set(i, (ends.get(i) ?? 0) + 1);
      const [hub] = [...ends].reduce((a, b) => (b[1] > a[1] ? b : a));
      const mine = left.filter((t) => t.start === hub || t.end === hub);
      left = left.filter((t) => t.start !== hub && t.end !== hub);
      this.todo.push(() => {
        const ways = this.walks!.from(
          hub,
          mine.map((t) => (t.start === hub ? t.end : t.start)),
        );
        const troops: Troop[] = [];
        for (const t of mine) {
          const found = ways.get(t.start === hub ? t.end : t.start);
          if (!found) continue;
          const walk = t.start === hub ? found : back(found);
          const colour = ROLES[t.role][this.tone];
          this.lay(walk, t.about, colour, t.start === t.about.from, t.count);
          troops.push({
            walk,
            colour,
            // Two or three are enough to show that somebody goes there.
            people: trips.length > 8 ? 1 : walk.length > this.tall * 24 ? 3 : 2,
            speed: Math.max(
              3.4 * this.tall,
              Math.min(9 * this.tall, walk.length / 8),
            ),
            leaving: !this.still,
            about: t.about,
          });
        }
        this.crowd.add(troops, this.tone, this.clock());
      });
    }
    // The first at once: it is the answer to a click.
    this.todo.shift()?.();
  }

  /** What is in the air when no building is pointed at: the links of the story, or
   *  else a little traffic between the files that have most to do with each other. */
  private base() {
    if (!this.city) return this.flights.set([]);
    this.shown = [];
    if (this.story.roles.size) {
      this.groups = gather(this.city, this.story);
      this.shown = this.pick(this.story, this.groups, this.open);
      const open = this.groups.filter((g) => g.key === this.open);
      return this.flights.set(this.routes(this.story, this.shown, open));
    }
    const { buildings, roads } = this.city;
    const often = new Map<number, number>();
    const arcs = (this.lively ? [...roads] : [])
      .sort((a, b) => b.count - a.count)
      .filter(({ from, to }) => {
        const [a, b] = [buildings[from], buildings[to]];
        if (a.layer === "test" || b.layer === "test") return false;
        if (Math.hypot(a.x - b.x, a.z - b.z) < 14) return false;
        // Not always the same file.
        if ([from, to].some((i) => (often.get(i) ?? 0) > 2)) return false;
        for (const i of [from, to]) often.set(i, (often.get(i) ?? 0) + 1);
        return true;
      })
      .slice(0, 8)
      .map(({ from, to, count }) => ({ from, to, count }));
    // The one whose card is open stays, whatever else there is.
    const { held } = this;
    if (held && !arcs.some((a) => this.same(held, a)))
      arcs.push({ from: held.from, to: held.to, count: 1 });
    const lines = arcs.map((a) => ({ ...a, role: "route" as const }));
    this.flights.set(
      this.routes(
        { roles: new Map(), arcs: [] },
        lines.map((arc) => ({ arc, real: arc })),
      ),
      "rest",
    );
  }

  /** What to draw of a story. A file in a large project can have hundreds of links, so
   *  each folder gets one line, and its files get theirs once it is opened. */
  private pick(story: Story, groups: Group[], open?: string): Line[] {
    const { arcs, from } = story;
    const plain = (arc: Arc) => ({ arc, real: arc });
    const group = groups.find((g) => g.key === open);
    let lines: Line[];
    if (group)
      lines = group.links.slice(0, MOST_LINES).map((n) => plain(arcs[n]));
    else {
      // All lines of a folder start from one roof in its middle.
      const homes = [...(from ?? [])].map((i) => this.city!.buildings[i]);
      const mid = (n: "x" | "z") =>
        homes.reduce((sum, b) => sum + b[n], 0) / homes.length;
      const [x, z] = [mid("x"), mid("z")];
      const far = (i: number) => {
        const b = this.city!.buildings[i];
        return Math.hypot(b.x - x, b.z - z);
      };
      const hub = [...(from ?? [])].sort((a, b) => far(a) - far(b))[0];
      const sorted = new Set(groups.flatMap((g) => g.links));
      lines = arcs.filter((_, n) => !sorted.has(n)).map(plain);
      for (const g of groups) {
        const real = arcs[g.links[0]];
        if (g.links.length < 2) lines.push(plain(real));
        else
          lines.push({
            arc: from!.has(real.from)
              ? { ...real, from: hub, count: g.count }
              : { ...real, to: hub, count: g.count },
            group: g,
            real,
          });
      }
    }
    // The one whose card is open stays, whatever else there is.
    const { held } = this;
    const kept = held && arcs.find((a) => this.same(held, a));
    if (kept && !lines.some((l) => this.same(kept, l.arc)))
      lines.push(plain(kept));
    return lines;
  }

  /** The way of each line through the air. Those of an opened folder share most of it,
   *  and part only when they are nearly there. */
  private routes(of: Story, lines: Line[], opened: Group[] = []): Route[] {
    const story = { ...of, arcs: lines.map((l) => l.arc) };
    const groups = opened.map((g) => ({
      ...g,
      links: g.links.slice(0, MOST_LINES).map((_, n) => n),
      members: g.links
        .slice(0, MOST_LINES)
        .map((_, n) => lines[n].arc)
        .map((a) => (of.from!.has(a.from) ? a.to : a.from)),
    }));
    const all = this.city!.buildings;
    const roof = (i: number): Point => {
      const b = all[i];
      return [b.x, b.y + b.h, b.z];
    };
    const middle = (of: number[]): Point => {
      const spots = [...new Set(of)].map(roof);
      const mean = (n: 0 | 2) =>
        spots.reduce((sum, p) => sum + p[n], 0) / spots.length;
      return [mean(0), Math.max(...spots.map((p) => p[1])), mean(2)];
    };
    /** Two points in the air on the way from a to b, a little to the right. */
    const gates = (a: Point, b: Point, aside: number, low: number): Point[] => {
      const [dx, dz] = [b[0] - a[0], b[2] - a[2]];
      const far = Math.hypot(dx, dz) || 1;
      const top = Math.max(a[1], b[1]) + 4.5 + 0.21 * far;
      const at = (t: number, y: number): Point => [
        a[0] + dx * t - (dz / far) * aside * (1 + 0.035 * far),
        y,
        a[2] + dz * t + (dx / far) * aside * (1 + 0.035 * far),
      ];
      return [at(0.22, top), at(0.74, b[1] + (top - b[1]) * low)];
    };
    const shared = new Map<number, [Point, Point]>();
    for (const g of groups) {
      if (g.links.length < 2) continue;
      const homes = g.links.map((n) => {
        const { from, to } = story.arcs[n];
        return story.from!.has(from) ? from : to;
      });
      const [near, far] = gates(middle(homes), middle(g.members), 1.3, 0.6);
      const out = story.from!.has(story.arcs[g.links[0]].from);
      for (const n of g.links) shared.set(n, out ? [near, far] : [far, near]);
    }
    const known = new Set(story.arcs.map((a) => a.from + ">" + a.to));
    // A report or a route does not say how often, but the streets know.
    const often = new Map(
      this.city!.roads.map((r) => [r.from + ">" + r.to, r.count]),
    );
    return story.arcs.map(({ from, to, role, count }, n) => {
      const [a, b] = [roof(from), roof(to)];
      const both = known.has(to + ">" + from);
      const [up, down] = shared.get(n) ?? gates(a, b, both ? 1 : 0, 1);
      return {
        link: { from, to },
        way: rise(a, up, down, b),
        colour: ROLES[role][this.tone],
        count: count ?? often.get(from + ">" + to) ?? 0,
        strong: role === "changed",
      };
    });
  }

  /** At rest, a building that is pointed at shows what it is linked with. */
  private sketch(now: number) {
    const i = this.story.roles.size || this.trip ? -1 : this.over;
    if (i !== this.wanted.building) this.wanted = { building: i, since: now };
    if (i === this.sketched) return;
    // Not for every building that the pointer only passes.
    if (i >= 0 && now - this.wanted.since < 130) {
      this.wake = Math.max(this.wake, now + 200);
      return;
    }
    this.sketched = i;
    this.ends.clear();
    if (i >= 0) {
      const near = around(this.city!, i, 24);
      const lines = this.pick(near, gather(this.city!, near));
      this.flights.set(this.routes(near, lines), "hint");
      for (const end of near.roles.keys()) if (end !== i) this.ends.add(end);
    } else if (this.flights.kind === "hint")
      this.flights.fade(() => this.base());
    this.aim();
    this.wake = Math.max(this.wake, now + 500);
  }

  /** One group was opened, and this building is not in it. */
  quiet(i: number) {
    const open = this.groups.find((g) => g.key === this.open);
    return !!open && !open.members.includes(i) && !this.story.from?.has(i);
  }
  /** Whether to write the name of a building on its roof. A folder's sign speaks for its
   *  files until it is opened. */
  named(i: number) {
    if (!this.groups.length || !this.story.roles.size) return true;
    if (this.open)
      return this.shown.some(({ arc }) => arc.from === i || arc.to === i);
    return this.groups.some((g) => g.links.length < 2 && g.members[0] === i);
  }
  private inGroup(key: string | undefined) {
    const group = this.groups.find((g) => g.key === key);
    if (!group) return undefined;
    const arcs = group.links.map((n) => this.story.arcs[n]);
    const line = this.shown.find((l) => l.group === group);
    const keys = new Set(
      [...arcs, ...(line ? [line.arc] : [])].map((a) => a.from + ">" + a.to),
    );
    return (l: Link) => keys.has(l.from + ">" + l.to);
  }
  /** The folder that a line stands for, if it is not a link of its own. */
  private standsFor(link: Link) {
    return this.shown.find(
      (l) => l.group && (this.same(link, l.arc) || this.same(link, l.real)),
    )?.group;
  }
  /** Draws the links of one folder, or one line for each folder again. Says whether that
   *  is something new. */
  unfold(key?: string) {
    if (key === this.open) return false;
    this.open = key;
    this.aimed = undefined;
    this.link = undefined;
    this.base();
    this.pave();
    this.aim();
    const group = this.groups.find((g) => g.key === key);
    if (group)
      this.frameOn([
        ...new Set(this.shown.flatMap(({ arc }) => [arc.from, arc.to])),
      ]);
    this.ask(600);
    return true;
  }
  /** The signs: where on the page the links of each group fly together. */
  signs() {
    // On board of a plane they would only fly past.
    if (this.flights.kind !== "story" || this.aboard) return [];
    const ready = this.flights.list.every((l) => l.drawn > 0.5);
    return this.groups
      .filter((g) => ready && g.links.length > 1)
      .filter((g) => !this.open || g.key === this.open)
      .map((group) => ({
        group,
        colour: ROLES[group.role][this.tone],
        lit: this.aimed === group.key,
        open: this.open === group.key,
        at: (t: number) => {
          const lines = this.shown.filter((l) =>
            this.open
              ? group.links.some((n) => this.story.arcs[n] === l.arc)
              : l.group === group,
          );
          const sum = [0, 0, 0];
          for (const { arc } of lines) {
            const way = this.flights.find(arc)!.way;
            const p = over(way, this.story.from!.has(arc.from) ? t : 1 - t);
            p.forEach((v, i) => (sum[i] += v / lines.length));
          }
          return this.onPage(sum[0], sum[1], sum[2]);
        },
      }));
  }
  /** The sign of a group is pointed at, or no longer. */
  touchSign(group: Group | undefined, x = 0, y = 0) {
    this.aimed = group?.key;
    this.touched = undefined;
    if (group) this.leave();
    else this.aim();
    this.onHover(undefined, x, y, group ? { group } : {});
    this.ask(500);
  }
  /** What the pointer was on is behind it. */
  private leave() {
    this.pointer = this.link = undefined;
    this.over = this.district = -1;
    this.shared.uOver.value.set(0, 0, 0, 0);
    this.aim();
  }

  /** The links overhead, and where each of them is on the page. */
  links() {
    if (this.aboard) return [];
    // Numbers only on what is looked at: on every line they would say little.
    const one = this.link ?? this.held;
    return this.flights.list
      .filter(
        (l) =>
          l.drawn > 0.6 &&
          l.count &&
          this.same(one, l.link) &&
          !this.standsFor(l.link),
      )
      .map(({ link, count, colour }) => ({
        link,
        // Of the city that is drawn, which a page may already have left behind.
        from: this.city!.buildings[link.from],
        to: this.city!.buildings[link.to],
        count,
        colour,
        lit: this.same(one, link),
        at: (t: number) => {
          const { x, y, z } = this.flights.at(link, t)!;
          return this.onPage(x, y, z);
        },
      }));
  }
  /** The number of a link is pointed at, or no longer. */
  touch(link: Link | undefined, x = 0, y = 0) {
    this.touched = link;
    if (link) {
      this.leave();
      this.link = link;
      this.aim();
      this.onHover(undefined, x, y, { link, overhead: true });
    }
    this.ask(500);
  }

  /** A path along one way. The more links it stands for, the wider it is. */
  private lay(
    walk: Walk,
    link: Link,
    colour: string,
    onward: boolean,
    count: number,
  ) {
    const lane = this.walks!.lane;
    const n = this.paths.length;
    const path = new Path(
      walk,
      link,
      {
        colour,
        night: this.tone === "dark",
        wide:
          Math.min(0.42, lane * 0.62) *
          (0.7 + 0.6 * Math.min(1, Math.log2(1 + count) / 6)),
        lane: [0, 1, -1, 2, -2][n % 5] / 2,
        street: lane * 2.6,
        onward,
        size: Math.min(1.1, Math.max(0.5, this.tall * 0.6)),
        still: this.still,
      },
      this.common,
      n,
    );
    this.paths.push(path);
    this.trails.add(path.group);
  }

  private same = (a: Link | undefined, b: Link) =>
    a?.from === b.from && a.to === b.to;
  /** The paths that stand out: the one pointed at, or all of one building. */
  private marked(): ((l: Link) => boolean) | undefined {
    const one = this.trip?.link ?? this.link ?? this.held;
    if (one) return (l) => this.same(one, l);
    const group = this.inGroup(this.aimed ?? this.open);
    if (group && this.over < 0 && this.toward < 0) return group;
    const i = this.toward >= 0 ? this.toward : this.over;
    // All of them lead to what was clicked, so pointing at it changes nothing.
    if (i < 0 || i === this.chosen?.building || this.story.from?.has(i))
      return undefined;
    // The line of its folder, or else its own.
    const line = this.shown.find((l) => l.group?.members.includes(i));
    if (line) return this.inGroup(line.group!.key);
    const touches = (l: Link) => l.from === i || l.to === i;
    return this.flights.list.some((l) => touches(l.link)) ? touches : group;
  }

  /** Keeps a link lit while its card is open. */
  hold(link: Link | undefined) {
    this.held = link;
    this.aim();
    this.ask(500);
  }
  /** Lights the paths of a building that is pointed at in a list. */
  hint(building: number) {
    this.toward = building;
    this.ask(500);
  }
  /** Goes along a link: through the streets with those who walk there, or behind a
   *  plane, this one or the next that sets off. */
  travel(link: Link, overhead = false, plane?: number) {
    const path = this.paths.find((p) => this.same(link, p.link));
    if (this.still || this.steady || !(overhead || path))
      return this.frameOn([link.from, link.to]);
    if (overhead && !this.flights.find(link)) {
      // A hint has taken the place of what flew here.
      this.held = link;
      this.sketched = -1;
      this.base();
    }
    if (overhead && !this.flights.board(link, plane)) return;
    this.turn(false);
    this.onStop();
    this.flight = undefined;
    this.moved = true;
    const start = performance.now() + 500;
    const long = overhead ? 0 : path!.walk.length;
    const speed = Math.max(9, Math.min(42, long / 4));
    this.trip = { link, long, start, speed, path: overhead ? undefined : path };
    this.ask();
  }
  /** The camera follows a plane. */
  private get aboard() {
    return !!this.trip && !this.trip.path;
  }
  private ride(now: number, passed: number) {
    const { link, long, start, speed, path } = this.trip!;
    if (!path) return this.chase(link, passed);
    const gone = Math.max(0, (now - start) / 1000) * speed;
    if (gone > long + speed * 0.6) {
      this.trip = undefined;
      return this.frameOn([link.from, link.to]);
    }
    const v = new Float32Array(8);
    along(path.walk, Math.min(long, gone), v, 0);
    along(path.walk, Math.max(0, Math.min(long - 0.6, gone - 0.5)), v, 4);
    const ahead = new THREE.Vector3(Math.sin(v[7]), 0, Math.cos(v[7]));
    const here = new THREE.Vector3(v[0], v[1], v[2]);
    const eye = here.clone().addScaledVector(ahead, -19);
    eye.y += 21;
    // Behind by a moment, which rounds off every corner.
    const k = 1 - Math.exp(-passed / 420);
    this.controls.target.lerp(here.addScaledVector(ahead, 5), k);
    this.camera.position.lerp(eye, k);
  }

  /** Behind and a little above a plane, until it has landed. */
  private chase(link: Link, passed: number) {
    const ride = this.flights.ride;
    if (!ride || ride.t > 0.992) {
      this.trip = undefined;
      this.flights.land();
      // From aside, to see the whole of the way.
      return this.frameOn([link.from, link.to], 1.1);
    }
    const ahead = ride.ahead.setY(ride.ahead.y * 0.4);
    if (ahead.lengthSq() < 0.05) ahead.set(0, 0, 1);
    ahead.normalize();
    const eye = ride.at.clone().addScaledVector(ahead, -27);
    eye.y += 9;
    const k = 1 - Math.exp(-passed / 330);
    this.controls.target.lerp(ride.at.addScaledVector(ahead, 9), k);
    this.camera.position.lerp(eye, k);
  }

  /** People who are only out and about: they go between files that are linked. */
  private stroll() {
    this.passers.clear();
    this.placed = false;
    this.errands = [];
    const city = this.city;
    if (!city || !this.walks) return;
    const links = new Map<number, Map<number, number>>();
    for (const r of city.roads)
      for (const [a, b] of [
        [r.from, r.to],
        [r.to, r.from],
      ]) {
        if (!links.has(a)) links.set(a, new Map());
        links.get(a)!.set(b, (links.get(a)!.get(b) ?? 0) + r.count);
      }
    // Without links there are still streets to walk in.
    if (links.size < 2)
      city.buildings.forEach((_, i) =>
        links.set(i, new Map([[(i + 1) % city.buildings.length, 1]])),
      );
    const busiest = [...links]
      .sort((a, b) => b[1].size - a[1].size)
      .filter((_, i) => i < 4 || i % 6 === 0)
      .slice(0, 10);
    // A few give life to the streets. More would hide them.
    const all = Math.min(44, 12 + this.files.length / 4);
    for (const [hub, others] of busiest) {
      const ends = [...others.keys()].filter((i) => i !== hub).slice(0, 4);
      if (!ends.length) continue;
      this.errands.push(() => {
        const ways = [...this.walks!.from(hub, ends).values()];
        this.passers.add(
          ways.map((walk) => ({
            walk,
            people: Math.max(
              1,
              Math.round(all / busiest.length / Math.max(1, ways.length)),
            ),
            speed: this.tall * 2.1,
            leaving: false,
          })),
          this.tone,
          this.clock(),
        );
      });
    }
  }

  /** Marks the district whose card is open. */
  enclose(path: string) {
    const d = this.city?.districts.find((d) => d.path === path);
    this.shared.uInside.value.set(d?.x ?? 0, d?.z ?? 0, d?.w ?? 0, d?.d ?? 0);
    this.ask(100);
  }

  /** Nobody walks while a panel hides the city, or when they are sent home. */
  set outdoors(on: boolean) {
    this.busy = on;
    this.ask(100);
  }
  set peopled(on: boolean) {
    this.passers.group.scale.setScalar(on ? 1 : 0);
    this.lively = on;
    if (this.flights.kind === "rest") this.base();
    this.ask(100);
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

  private aimRay(x: number, y: number) {
    const { w, h } = this.size;
    this.ray.setFromCamera(
      new THREE.Vector2((x / w) * 2 - 1, 1 - (y / h) * 2),
      this.camera,
    );
  }
  private at(x: number, y: number): Hit | undefined {
    this.aimRay(x, y);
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
    this.reached = best?.distance ?? Infinity;
    return best?.hit;
  }

  /** What else is at this point: someone on their way, a path, or a district. */
  private under(hit: Hit | undefined, x: number, y: number): Under {
    const page = (x: number, y: number, z: number) => this.onPage(x, y, z);
    const eye = this.camera.position;
    // Not through a building.
    const seen = (at: THREE.Vector3) => eye.distanceTo(at) < this.reached + 1;
    // Overhead comes first: nothing but a tower stands before it.
    const whole = (link: Link, more = {}): Under => {
      const group = this.standsFor(link);
      return group ? { group } : { link, ...more };
    };
    const sky = this.flights.near(page, x, y);
    if (sky && sky.far < (hit ? 6 : 10) && seen(sky.at))
      return whole(sky.link, { overhead: true, plane: sky.plane });
    const one = this.crowd.near(page, x, y, hit ? 8 : 11);
    if (one && seen(one.at)) return whole({ from: one.from, to: one.to });
    let best = hit ? 7 : 11,
      link: Link | undefined;
    for (const p of this.paths) {
      const { far, at } = p.near(page, eye, x, y);
      if (far < best && seen(at)) {
        best = far;
        link = p.link;
      }
    }
    if (link) return whole(link);
    if (hit || !this.steps?.visible) return {};
    const [first] = this.ray.intersectObject(this.steps, false);
    return first ? { district: first.instanceId } : {};
  }

  /** Finds out what the pointer is on, when it or the city has moved. */
  private look(x: number, y: number, now: number) {
    this.looked = true;
    this.lookedAt = now;
    const hit = this.at(x, y);
    const under = this.under(hit, x, y);
    const line = under.link || under.group;
    const over = line ? -1 : (hit?.building ?? -1),
      district = under.district ?? -1;
    const other = under.link ? !this.same(this.link, under.link) : !!this.link;
    if (over !== this.over || other || this.aimed !== under.group?.key) {
      this.over = over;
      this.aimed = under.group?.key;
      this.link = under.link;
      this.aim();
      this.wake = Math.max(this.wake, now + 400);
    }
    if (district !== this.district) {
      this.district = district;
      const d = this.city!.districts[district];
      this.shared.uOver.value.set(d?.x ?? 0, d?.z ?? 0, d?.w ?? 0, d?.d ?? 0);
    }
    this.renderer.domElement.style.cursor =
      over >= 0 || district >= 0 || line ? "pointer" : "";
    this.onHover(line ? undefined : hit, x, y, under);
  }

  // ---- Drawing ----

  /** Keep drawing for this long. */
  private ask(lasts = 0) {
    if (this.gone) return;
    this.wake = Math.max(this.wake, performance.now() + lasts);
    this.idle = false;
    if (!this.frame) this.last = performance.now();
    this.again();
  }
  private again() {
    if (!this.frame) this.frame = requestAnimationFrame(this.draw);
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

  /** Without a graphics card, or with a weak one, the processor draws every point,
   *  and the city seems to stand still. Fewer points then keep it moving. */
  private measure(passed: number) {
    // The page was hidden, or it is still being set up.
    if (passed > 1000 || performance.now() - this.opened < 3000) return;
    const { pace } = this;
    pace.spent += passed;
    if (++pace.frames < 20) return;
    const slow = pace.spent / pace.frames > 45;
    this.pace = { spent: 0, frames: 0 };
    if (!slow || this.sharp < 0.5) return;
    this.sharp *= 0.75;
    this.resize();
  }

  private draw = () => {
    this.frame = 0;
    const now = performance.now();
    if (this.idle && now - this.last < 28) return this.again();
    this.measure(now - this.last);
    const passed = Math.min(80, now - this.last);
    this.last = now;
    if (!this.city) return;
    // One way a picture, those of the story first.
    const next = this.todo.shift() ?? (this.busy && this.errands.shift());
    if (next) next();

    if (this.flight) {
      const f = this.flight;
      const t = Math.min(1, (now - f.start) / f.lasts);
      const ease = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      this.camera.position.lerpVectors(f.from, f.to, ease);
      this.controls.target.lerpVectors(f.look, f.aim, ease);
      if (t === 1) this.flight = undefined;
    }
    if (this.trip) this.ride(now, passed);
    if (this.turning === "sway")
      this.controls.autoRotateSpeed = 0.5 * Math.cos((now - this.born) / 7000);
    this.controls.update(passed / 1000);

    if (this.pointer && !this.flight && !this.trip) {
      // Planes also fly past a pointer that does not move.
      if (!this.looked || (this.flights.count && now - this.lookedAt > 110))
        this.look(this.pointer.x, this.pointer.y, now);
    } else if (
      !this.touched &&
      (this.over >= 0 || this.district >= 0 || this.link)
    ) {
      this.over = this.district = -1;
      this.link = undefined;
      this.shared.uOver.value.set(0, 0, 0, 0);
      this.aim();
      this.wake = Math.max(this.wake, now + 400);
      this.onHover(undefined, 0, 0, {});
    }

    this.sketch(now);

    let moving = false;
    if (!this.calm) {
      const step = this.still ? 1 : 1 - Math.exp(-passed / 130);
      const a = this.settle(this.blocks, this.files, step, now),
        b = this.settle(this.silos, this.stores, step, now);
      moving = a || b;
      this.calm = !moving;
    }
    const risen = now - this.born > 1500;
    for (const o of this.town.children)
      if (o.name === "after" && o.visible !== risen) {
        o.visible = risen;
        this.renderer.shadowMap.needsUpdate = true;
      }

    const f =
      this.size.h / 2 / Math.tan(((this.camera.fov / 2) * Math.PI) / 180);
    const far = this.camera.position.distanceTo(this.controls.target);
    this.flights.group.visible = risen;
    if (this.paths.length || this.flights.count) {
      const marked = this.marked();
      this.common.uTime.value = this.clock(now) / 1000;
      this.common.uPixel.value = 1 / f;
      this.common.uSpan.value = Math.max(this.walks!.lane * 0.6, (far * 2) / f);
      const hush = marked ? 1 : 0;
      this.common.uHush.value +=
        (hush - this.common.uHush.value) *
        (this.still ? 1 : 1 - Math.exp(-passed / 90));
      for (const p of this.paths) p.step(now, passed, !!marked?.(p.link));
      this.flights.step(
        now,
        passed,
        this.camera.position,
        marked,
        this.trip ? undefined : this.link,
      );
    }
    const walking = this.busy && !this.still;
    if (risen && (walking || !this.placed)) {
      // From far away they are drawn a little larger, or nobody would see them.
      const tall =
        this.tall * Math.min(2, Math.max(1, (9 * far) / (f * this.tall)));
      for (const p of [this.crowd, this.passers])
        if (p.walking) p.move(this.clock(now), tall, this.walks!.lane);
      this.placed = !this.todo.length && !this.errands.length;
    }
    // On a flight along a link it would be in the way.
    this.pin.scale.setScalar(this.aboard ? 0 : 1);
    if (this.pin.visible && !this.still)
      this.pin.position.y =
        this.pin.userData.y + Math.sin(this.clock(now) / 420) * 0.5;

    this.renderer.render(this.scene, this.camera);
    this.onFrame();
    const story =
      !this.still &&
      (this.paths.length > 0 ||
        (this.flights.count > 0 && this.flights.kind !== "rest") ||
        this.pin.visible);
    const queue = this.todo.length + (this.busy ? this.errands.length : 0);
    const other =
      moving ||
      !!this.flight ||
      !!this.trip ||
      !!this.turning ||
      !!queue ||
      now < this.wake;
    // Moving the camera has already asked for the next picture: a second request
    // would double the work with every frame.
    if (!other && !(this.busy && story)) {
      const out =
        walking &&
        ((this.passers.walking && this.passers.group.visible) ||
          this.flights.count > 0);
      if (!out && !(this.busy && this.crowd.walking && walking)) return;
      this.idle = true;
    }
    this.again();
  };
}

function corners({ min, max }: THREE.Box3) {
  return [min.x, max.x].flatMap((x) =>
    [min.y, max.y].flatMap((y) =>
      [min.z, max.z].map((z) => new THREE.Vector3(x, y, z)),
    ),
  );
}
