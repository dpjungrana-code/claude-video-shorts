// Instanced window grids and a skyline city: hundreds to thousands of lit / unlit windows in ONE draw call each, so a
// night city glows everywhere at almost no GPU cost. Lit windows are HDR (> 1) and bloom; unlit ones are dark glass.
// Every window is a quad a few cm proud of its facade on the NOINK layer (the ink pass does not outline them). Day
// colours (sky reflections, no glow) are swapped in by setNight(false): one buffer update, only when it changes.
import * as THREE from "three";
import { lam } from "./build";
import { NOINK } from "./ink";

export type Facade = {
  /** bottom-left corner of the window area (parent space), seen from outside */ o: [number, number, number];
  /** unit vector along the facade to the right (x, z) as seen from outside */ right: [number, number];
  /** unit outward normal (x, z) */ n: [number, number];
  w: number; h: number; floor?: number; bay?: number; lit?: number; seed?: number; skip?: (col: number, row: number) => boolean;
};
const hash = (a: number, b: number) => { const v = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return v - Math.floor(v); };

let paneTex: THREE.CanvasTexture | null = null;
/** one window: bright pane with a soft vertical falloff, a mullion and a curtain edge (so a lit grid is not flat) */
const pane = () => {
  if (paneTex) return paneTex;
  const c = document.createElement("canvas"); c.width = 64; c.height = 64;
  const g = c.getContext("2d")!, gr = g.createLinearGradient(0, 0, 0, 64);
  gr.addColorStop(0, "#ffffff"); gr.addColorStop(1, "#c9c9c9");
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  g.fillStyle = "rgba(0,0,0,0.55)"; g.fillRect(30, 0, 4, 64); g.fillRect(0, 0, 64, 4); g.fillRect(0, 60, 64, 4); g.fillRect(0, 0, 4, 64); g.fillRect(60, 0, 4, 64);
  g.fillStyle = "rgba(0,0,0,0.22)"; g.fillRect(4, 4, 12, 56);
  paneTex = new THREE.CanvasTexture(c); paneTex.colorSpace = THREE.SRGBColorSpace;
  return paneTex;
};

const WARM = [new THREE.Color(1.0, 0.78, 0.42), new THREE.Color(1.0, 0.86, 0.6), new THREE.Color(0.95, 0.66, 0.36)];
const COOL = [new THREE.Color(0.72, 0.86, 1.0), new THREE.Color(0.86, 0.94, 1.0)];
const OFF = new THREE.Color(0.05, 0.06, 0.11);

export class WindowGrid {
  mesh: THREE.InstancedMesh; count: number;
  private night: Float32Array; private day: Float32Array; private isNight: boolean | null = null;
  constructor(parent: THREE.Object3D, facades: Facade[], o: { glow?: number; size?: [number, number] } = {}) {
    const items: { m: THREE.Matrix4; n: THREE.Color; d: THREE.Color }[] = [];
    const glow = o.glow ?? 2.1, [fw, fh] = o.size ?? [0.62, 0.55];
    const q = new THREE.Quaternion(), s = new THREE.Vector3(1, 1, 1), p = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0);
    for (const f of facades) {
      const floor = f.floor ?? 3.1, bay = f.bay ?? 1.6, cols = Math.max(1, Math.floor(f.w / bay)), rows = Math.max(1, Math.floor(f.h / floor));
      const yaw = Math.atan2(f.n[0], f.n[1]);
      q.setFromAxisAngle(up, yaw);
      const sd = f.seed ?? 1, lit = f.lit ?? 0.55;
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        if (f.skip?.(c, r)) continue;
        const u = (c + 0.5) * (f.w / cols), v = (r + 0.55) * floor;
        p.set(f.o[0] + f.right[0] * u + f.n[0] * 0.04, f.o[1] + v, f.o[2] + f.right[1] * u + f.n[1] * 0.04);
        s.set(bay * fw, floor * fh, 1);
        const h1 = hash(sd + c * 0.37, r * 1.13 + sd), h2 = hash(sd * 3.1 + r, c * 7.7);
        const on = h1 < lit, warm = h2 < 0.78;
        const k = on ? glow * (0.7 + 0.6 * hash(c + sd, r + 5)) : 1;
        const nc = on ? (warm ? WARM[(c + r) % 3] : COOL[(c + r) % 2]).clone().multiplyScalar(k) : OFF.clone();
        const dc = new THREE.Color().setHSL(0.6, 0.25, 0.55 + 0.2 * h2);
        items.push({ m: new THREE.Matrix4().compose(p, q, s), n: nc, d: dc });
      }
    }
    this.count = items.length;
    this.night = new Float32Array(items.length * 3); this.day = new Float32Array(items.length * 3);
    items.forEach((it, i) => { it.n.toArray(this.night, i * 3); it.d.toArray(this.day, i * 3); });
    const mat = new THREE.MeshBasicMaterial({ map: pane(), toneMapped: true });
    this.mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), mat, Math.max(1, items.length));
    items.forEach((it, i) => this.mesh.setMatrixAt(i, it.m));
    this.mesh.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(this.night), 3);
    this.mesh.count = items.length;
    this.mesh.layers.set(NOINK); this.mesh.frustumCulled = false; this.mesh.matrixAutoUpdate = false;
    parent.add(this.mesh);
  }
  setNight(night: boolean) {
    if (this.isNight === night) return;
    this.isNight = night;
    (this.mesh.instanceColor!.array as Float32Array).set(night ? this.night : this.day);
    this.mesh.instanceColor!.needsUpdate = true;
  }
}

/** a skyline city of instanced towers (one mesh) + their window grids (one mesh) + blinking red roof beacons.
 *  Towers fill a ring [r0, r1] around `c` (parent space), `keep` vetoes spots (streets, the hero building). */
export class City {
  towers: THREE.InstancedMesh; windows: WindowGrid; beacons: THREE.InstancedMesh;
  constructor(parent: THREE.Object3D, o: { c: [number, number]; r0: number; r1: number; n: number; y0?: number; hMin?: number; hMax?: number; seed?: number; keep?: (x: number, z: number) => boolean }) {
    const y0 = o.y0 ?? 0, sd = o.seed ?? 7, facades: Facade[] = [], boxes: { x: number; z: number; w: number; d: number; h: number }[] = [];
    for (let i = 0; i < o.n * 3 && boxes.length < o.n; i++) {
      const a = hash(sd, i) * Math.PI * 2, r = o.r0 + (o.r1 - o.r0) * Math.sqrt(hash(i, sd + 2));
      const x = o.c[0] + r * Math.sin(a), z = o.c[1] + r * Math.cos(a);
      if (o.keep && !o.keep(x, z)) continue;
      const w = 8 + 10 * hash(i, 3), d = 8 + 10 * hash(i, 4), far = (r - o.r0) / Math.max(1, o.r1 - o.r0);
      const h = (o.hMin ?? 12) + ((o.hMax ?? 70) - (o.hMin ?? 12)) * hash(i, 5) ** 1.6 * (0.6 + 0.6 * far);
      if (boxes.some((b) => Math.abs(b.x - x) < (b.w + w) / 2 + 2 && Math.abs(b.z - z) < (b.d + d) / 2 + 2)) continue;
      boxes.push({ x, z, w, d, h });
      // the four faces, floors every 3.2 m (the face toward the centre is the one we mostly see)
      const fc: [Facade["o"], [number, number], [number, number], number][] = [
        [[x - w / 2, y0, z + d / 2], [1, 0], [0, 1], w], [[x + w / 2, y0, z - d / 2], [-1, 0], [0, -1], w],
        [[x + w / 2, y0, z + d / 2], [0, -1], [1, 0], d], [[x - w / 2, y0, z - d / 2], [0, 1], [-1, 0], d],
      ];
      fc.forEach(([org, rt, n, len], k) => facades.push({ o: org, right: rt, n, w: len, h: h - 3, floor: 3.2, bay: 1.9, lit: 0.42 + 0.25 * hash(i, k), seed: i * 4 + k }));
    }
    const mats = lam("cityTower", () => ({ color: "#ffffff" }));
    this.towers = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0), mats, boxes.length);
    const m = new THREE.Matrix4(), col = new THREE.Color();
    const pal = ["#3a3f5a", "#4a4560", "#343a52", "#505670", "#3f4a5e", "#5a5270"];
    boxes.forEach((b, i) => {
      this.towers.setMatrixAt(i, m.makeScale(b.w, b.h, b.d).setPosition(b.x, y0, b.z));
      this.towers.setColorAt(i, col.set(pal[i % pal.length]));
    });
    this.towers.castShadow = false; this.towers.receiveShadow = false; this.towers.frustumCulled = false;
    parent.add(this.towers);
    this.windows = new WindowGrid(parent, facades, { glow: 2.3, size: [0.6, 0.5] });
    const tall = boxes.filter((b) => b.h > 40);
    this.beacons = new THREE.InstancedMesh(new THREE.SphereGeometry(0.35, 8, 6), new THREE.MeshBasicMaterial({ color: new THREE.Color(6, 0.3, 0.25) }), Math.max(1, tall.length));
    tall.forEach((b, i) => this.beacons.setMatrixAt(i, m.makeTranslation(b.x, y0 + b.h + 0.6, b.z)));
    this.beacons.count = tall.length; this.beacons.layers.set(NOINK); this.beacons.frustumCulled = false;
    parent.add(this.beacons);
  }
  update(t: number, night: boolean) {
    this.windows.setNight(night);
    this.beacons.visible = night && Math.floor(t * 1.2) % 2 === 0;
  }
}
