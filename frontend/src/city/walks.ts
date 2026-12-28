// Finds the way on foot between two buildings, along the streets. No DOM, no WebGL.
import type { City } from "./model";

/** The way itself: a point every `STRIDE`, as x, y and z. */
export type Walk = { points: Float32Array; length: number };
export const STRIDE = 0.5;

const STREET = 10,
  GROUND = 26,
  // Never walked through where there is another way, but no building is cut off.
  WALL = 700;

/** The ground of a city as a fine grid, with what each step on it costs. */
export class Walks {
  readonly cell: number;
  /** How far from the middle of a street people keep. */
  readonly lane: number;
  private cols: number;
  private rows: number;
  private left: number;
  private top: number;
  private cost: Uint16Array;
  private high: Float32Array;

  constructor(private city: City) {
    const { buildings, districts, streets, width, depth } = city;
    const stores = buildings.filter((b) => b.store);
    const rim = 2.5;
    this.left = -width / 2 - rim;
    this.top = -depth / 2 - rim;
    const right = Math.max(width / 2 + rim, ...stores.map((b) => b.x + 5));
    // Every street has to be wider than a cell, or nobody could walk along it.
    const narrow = Math.min(...streets.map((s) => s.wide));
    this.lane = narrow * 0.24;
    this.cell = Math.min(0.8, Math.max(0.24, narrow * 0.8));
    this.cols = Math.ceil((right - this.left) / this.cell);
    this.rows = Math.ceil((depth + 2 * rim) / this.cell);
    const cells = this.cols * this.rows;
    this.cost = new Uint16Array(cells);
    this.high = new Float32Array(cells);
    this.fill(0, 0, width + 2 * rim, depth + 2 * rim, (i) => {
      this.cost[i] = GROUND;
    });
    for (const d of districts)
      this.fill(d.x, d.z, d.w, d.d, (i) => {
        this.high[i] = Math.max(this.high[i], d.y);
      });
    for (const s of streets)
      this.fill(
        (s.x0 + s.x1) / 2,
        (s.z0 + s.z1) / 2,
        Math.abs(s.x1 - s.x0) + s.wide,
        Math.abs(s.z1 - s.z0) + s.wide,
        (i) => {
          this.cost[i] = STREET;
        },
      );
    for (const b of quay(city))
      this.fill(b.x, b.z, b.w, b.d, (i) => {
        this.cost[i] = STREET;
      });
    for (const b of buildings)
      this.fill(b.x, b.z, b.w, b.d, (i) => {
        this.cost[i] = WALL;
      });
  }

  private fill(
    x: number,
    z: number,
    w: number,
    d: number,
    act: (cell: number) => void,
  ) {
    const span = (from: number, to: number, least: number, most: number) => [
      Math.max(0, Math.ceil((from - least) / this.cell - 0.5)),
      Math.min(most - 1, Math.floor((to - least) / this.cell - 0.5)),
    ];
    const [c0, c1] = span(x - w / 2, x + w / 2, this.left, this.cols);
    const [r0, r1] = span(z - d / 2, z + d / 2, this.top, this.rows);
    for (let r = r0; r <= r1; r++)
      for (let c = c0; c <= c1; c++) act(r * this.cols + c);
  }

  private index(x: number, z: number) {
    const c = Math.floor((x - this.left) / this.cell),
      r = Math.floor((z - this.top) / this.cell);
    return (
      Math.max(0, Math.min(this.rows - 1, r)) * this.cols +
      Math.max(0, Math.min(this.cols - 1, c))
    );
  }
  private centre(i: number): [number, number] {
    return [
      this.left + ((i % this.cols) + 0.5) * this.cell,
      this.top + (Math.floor(i / this.cols) + 0.5) * this.cell,
    ];
  }

  /** The ground is this high here. */
  height = (x: number, z: number) => this.high[this.index(x, z)];
  /** Open ground: no street and no building. */
  free = (x: number, z: number) => this.cost[this.index(x, z)] === GROUND;

  /** A door in the middle of each side: on the wall, and one step outside. */
  private doors(building: number) {
    const b = this.city.buildings[building];
    const out = this.cell * 0.75;
    return (
      [
        [0, 1],
        [1, 0],
        [-1, 0],
        [0, -1],
      ] as const
    ).map(([x, z]) => {
      const wall: [number, number] = [b.x + (x * b.w) / 2, b.z + (z * b.d) / 2];
      return { wall, cell: this.index(wall[0] + x * out, wall[1] + z * out) };
    });
  }

  /** The shortest ways from one building to each of these. */
  from(start: number, targets: number[]): Map<number, Walk> {
    const { cols, rows, cost } = this;
    const best = new Uint32Array(cols * rows).fill(0xffffffff);
    const before = new Int32Array(cols * rows).fill(-1);
    // A step costs little, so cells wait in a ring of lists, one for each total.
    const ring: number[][] = Array.from({ length: 1024 }, () => []);
    let waiting = 0;
    const put = (i: number, total: number) => {
      ring[total % 1024].push(i);
      waiting++;
    };
    const exits = this.doors(start);
    for (const door of exits) {
      best[door.cell] = 0;
      put(door.cell, 0);
    }
    const ends = new Map(targets.map((t) => [t, this.doors(t)]));
    const open = new Set([...ends.values()].flat().map((d) => d.cell));
    const around = [
      -1,
      1,
      -cols,
      cols,
      -cols - 1,
      1 - cols,
      cols - 1,
      cols + 1,
    ];
    for (let total = 0; waiting && open.size; total++) {
      const list = ring[total % 1024];
      while (list.length) {
        const i = list.pop()!;
        waiting--;
        if (best[i] !== total) continue;
        open.delete(i);
        const c = i % cols;
        for (let n = 0; n < 8; n++) {
          const to = i + around[n];
          if (to < 0 || to >= best.length) continue;
          if (Math.abs((to % cols) - c) > 1 || !cost[to]) continue;
          const step = (total + (n < 4 ? cost[to] : (cost[to] * 14) / 10)) | 0;
          if (step >= best[to]) continue;
          best[to] = step;
          before[to] = i;
          put(to, step);
        }
      }
    }
    const found = new Map<number, Walk>();
    for (const [target, doors] of ends) {
      const door = doors.reduce((a, b) =>
        best[b.cell] < best[a.cell] ? b : a,
      );
      if (best[door.cell] === 0xffffffff) continue;
      const cells: number[] = [];
      for (let i = door.cell; i >= 0; i = before[i]) cells.push(i);
      cells.reverse();
      const exit = exits.find((e) => e.cell === cells[0])!;
      found.set(
        target,
        this.pace([exit.wall, ...this.corners(cells), door.wall]),
      );
    }
    return found;
  }

  /** Only where the way turns, which leaves long straight stretches. */
  private corners(cells: number[]) {
    return cells
      .filter(
        (i, n) =>
          !n || n === cells.length - 1 || i - cells[n - 1] !== cells[n + 1] - i,
      )
      .map((i) => this.centre(i));
  }

  /** Rounds the corners off, and puts a point at every stride. */
  private pace(line: [number, number][]): Walk {
    const reach = this.cell * 1.6;
    for (let round = 0; round < 2; round++) {
      const next = [line[0]];
      for (let i = 1; i < line.length - 1; i++) {
        const [x, z] = line[i];
        for (const [ox, oz] of [line[i - 1], line[i + 1]]) {
          const far = Math.hypot(ox - x, oz - z) || 1;
          const t = Math.min(0.3, reach / far);
          next.push([x + (ox - x) * t, z + (oz - z) * t]);
        }
      }
      next.push(line[line.length - 1]);
      line = next;
    }
    let length = 0;
    const along = line.map(([x, z], i) => {
      if (i) length += Math.hypot(x - line[i - 1][0], z - line[i - 1][1]);
      return length;
    });
    const count = Math.max(2, Math.ceil(length / STRIDE) + 1);
    const points = new Float32Array(count * 3);
    let at = 1;
    for (let n = 0; n < count; n++) {
      const s = Math.min(length, n * STRIDE);
      while (at < line.length - 1 && along[at] < s) at++;
      const gap = along[at] - along[at - 1] || 1;
      const t = Math.max(0, Math.min(1, (s - along[at - 1]) / gap));
      const x = line[at - 1][0] + (line[at][0] - line[at - 1][0]) * t,
        z = line[at - 1][1] + (line[at][1] - line[at - 1][1]) * t;
      points.set([x, this.height(x, z), z], n * 3);
    }
    // Up and down the steps between districts by a ramp, not a jump.
    for (let round = 0; round < 2; round++)
      for (let n = 1; n < count - 1; n++)
        points[n * 3 + 1] =
          (points[n * 3 - 2] + 2 * points[n * 3 + 1] + points[n * 3 + 4]) / 4;
    return { points, length };
  }
}

/** The same way, walked from its other end. */
export function back(walk: Walk): Walk {
  const { points, length } = walk;
  const count = points.length / 3;
  const turned = new Float32Array(points.length);
  for (let n = 0; n < count; n++)
    turned.set(points.subarray(n * 3, n * 3 + 3), (count - 1 - n) * 3);
  return { points: turned, length };
}

/** The harbour with the data stores, and the bridge that leads there. */
export function quay(city: City) {
  const stores = city.buildings.filter((b) => b.store);
  if (!stores.length) return [];
  const xs = stores.map((b) => b.x),
    zs = stores.map((b) => b.z);
  const x0 = Math.min(...xs) - 5,
    x1 = Math.max(...xs) + 5,
    z0 = Math.min(...zs) - 5,
    z1 = Math.max(...zs) + 5;
  const edge = city.width / 2;
  return [
    { x: (x0 + x1) / 2, z: (z0 + z1) / 2, w: x1 - x0, d: z1 - z0 },
    { x: (edge + x0) / 2 + 1, z: (z0 + z1) / 2, w: x0 - edge + 2, d: 3 },
  ];
}

/** Where on a walk someone is after so many units, and which way they look. */
export function along(walk: Walk, s: number, out: Float32Array, at: number) {
  const last = walk.points.length / 3 - 1;
  const t = Math.max(0, Math.min(last - 0.001, s / STRIDE));
  const i = Math.floor(t) * 3,
    f = t - Math.floor(t),
    p = walk.points;
  for (let k = 0; k < 3; k++)
    out[at + k] = p[i + k] + (p[i + 3 + k] - p[i + k]) * f;
  // Looking a little ahead turns people smoothly.
  const a = Math.max(0, Math.floor(t) - 1) * 3,
    b = Math.min(last, Math.floor(t) + 2) * 3;
  out[at + 3] = Math.atan2(p[b] - p[a], p[b + 2] - p[a + 2]);
}
