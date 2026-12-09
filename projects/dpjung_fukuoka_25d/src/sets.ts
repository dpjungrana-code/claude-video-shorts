// The Fukuoka short's painted 3D world for the continuous-camera choreography: four dense sets in one scene, each at
// its own origin and shown only for its shots. Built to be flown THROUGH (doorways, windows, overhead cranes):
//   street   Fukuoka night street (Nakasu-like): wet asphalt, tiled sidewalks with 点字ブロック, shop facades with lit
//            windows, neon / コンビニ / 居酒屋 / 薬局 signs, red lanterns, street lamps, utility poles + wires, vending
//            machines, an instanced skyline of towers with hundreds of glowing windows behind, instanced commuters in
//            suits on both sidewalks, and the curved Crown-style パトカー.
//   apt      the 1K apartment (7th floor) INSIDE its building: packed room (desk, bookshelf, TV, wall clock with moving
//            hands, 11月 calendar, 誠実 scroll, certificate, kitchenette with a knife block), an open window onto a
//            balcony, the open-air corridor with the 305号室 door, the building's facades with instanced lit windows
//            and balconies, and an instanced night city all around (for doorway fly-throughs and window pull-outs).
//   prosInt  the prosecutor's office (検事室) + its corridor (福岡地方検察庁 / 検事室 / キャリア開発室 plaques), desk,
//            stamp, documents, bookshelves, scroll, certificates, clock, 11月16日 calendar, flag, sofa set.
//   interro  警察署 取調室: block walls, one-way mirror, metal table, filing cabinets, scribe desk, blinds, clock,
//            calendar, 正義 scroll, 防犯 poster, fluorescent light.
// Every material is two-tone (engine shade.ts) except signs and light sources (unlit, FrontSide). Interior walls are
// separate meshes with an inward normal (cutaway: a wall the lens is behind is hidden); exterior faces are separate,
// outward, single-sided quads, so from inside they are invisible and from outside the building is whole. All text is
// on signPlane()s: never mirrored. `obstacles` lists solid volumes (scripts/check-shots.ts keeps lens + car clear).
import * as THREE from "three";
import { Batch, V, lam, phong, unlit, boxGeo, boxAt, cylAt, floorQuad, wallQuad, signPlane, quad } from "../../../engines/cartoon_3d_short/src/engine/build";
import { NOINK } from "../../../engines/cartoon_3d_short/src/engine/ink";
import { CrowdSystem, sidewalkAgents } from "../../../engines/cartoon_3d_short/src/engine/crowd";
import { City, WindowGrid } from "../../../engines/cartoon_3d_short/src/engine/windows";
import { buildPatrolCar, PatrolCar } from "../../../engines/cartoon_3d_short/src/engine/patrolcar";
import { signTex, signAR, SignName } from "./signs";
import * as P from "./paintjp";
import { L_CROWD } from "./castlooks";

export type SetName = "street" | "apt" | "prosInt" | "interro";
export type V3 = [number, number, number];
export const ORIGIN: Record<SetName, V3> = { street: [0, 0, 0], apt: [1000, 0, 0], prosInt: [2000, 0, 0], interro: [3000, 0, 0] };
export const SET_NAMES: SetName[] = ["street", "apt", "prosInt", "interro"];

type Wall = { mesh: THREE.Object3D; p: THREE.Vector3; n: THREE.Vector3 };
/** a solid volume (set-local AABB) the lens and the car must keep clear of */
export type Obstacle = { min: V3; max: V3; what: string };
export type Clock = { set: SetName; hour: THREE.Object3D; min: THREE.Object3D; sec: THREE.Object3D; h0: number };
export type SetHandles = {
  groups: Record<SetName, THREE.Group>;
  walls: Record<SetName, Wall[]>;
  obstacles: Record<SetName, Obstacle[]>;
  nightOnly: THREE.Object3D[]; dayOnly: THREE.Object3D[];
  car: PatrolCar;
  aptDoor: THREE.Group; prosDoor: THREE.Group;
  knife3d: THREE.Group; card3d: THREE.Group;
  stamp3d: THREE.Group; stampMark: THREE.Mesh;
  clocks: Clock[];
  crowd: CrowdSystem; cities: Partial<Record<SetName, City>>; grids: WindowGrid[];
};

// ---------------- shared materials ----------------
const M = {
  asphalt: () => phong("asphaltWet", () => ({ map: P.rep(P.asphalt(), 1, 1), specular: "#5a6280", shininess: 55 })),
  walk: () => lam("walk", () => ({ map: P.sidewalk() })),
  tactile: () => lam("tactile", () => ({ map: P.tactile() })),
  white: () => lam("paintWhite", () => ({ color: "#f2efe6" })),
  curb: () => lam("curb", () => ({ color: "#b9b2a6" })),
  pole: () => phong("pole", () => ({ color: "#4a4f5c", specular: "#777", shininess: 40 })),
  concrete: () => lam("concretePole", () => ({ color: "#b8b4ab" })),
  black: () => phong("carBlack", () => ({ color: "#17191f", specular: "#8a8f99", shininess: 70 })),
  wood: () => lam("woodWarm", () => ({ color: "#a8724a" })),
  woodDark: () => lam("woodDark", () => ({ color: "#6e4a30" })),
  steel: () => phong("steel", () => ({ color: "#b9bec8", specular: "#ffffff", shininess: 60 })),
  leaf: (k: number) => { const i = ((k % 3) + 3) % 3; return lam("leaf" + i, () => ({ color: ["#4f9a46", "#5aa64c", "#468c40"][i] })); },
  bark: () => lam("bark", () => ({ color: "#7a5236" })),
  alu: () => phong("alu", () => ({ color: "#c9cdd4", specular: "#ffffff", shininess: 50 })),
  frame: () => phong("frameDark", () => ({ color: "#2a2f3a", specular: "#888", shininess: 40 })),
  paper: () => lam("paper", () => ({ color: "#f4efe2" })),
  manila: () => lam("manila", () => ({ color: "#e9c46a" })),
};
const lampMat = (k = 3.2) => unlit("lamp" + k, () => ({ color: new THREE.Color(k, k * 0.86, k * 0.62), toneMapped: true }));
const glowMat = (col: string, k: number) => unlit(`glow${col}${k}`, () => ({ color: new THREE.Color(col).multiplyScalar(k) }));
const haloMat = (col: string, k = 1.4) => new THREE.SpriteMaterial({ map: P.halo(), color: new THREE.Color(col).multiplyScalar(k), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false });
const uvFull = (g: THREE.BufferGeometry) => { g.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2)); return g; };
const mesh = (geo: THREE.BufferGeometry, mat: THREE.Material) => { const m = new THREE.Mesh(geo, mat); m.castShadow = false; m.receiveShadow = true; return m; };

/** sign on a projecting board: two back-to-back FrontSide planes (readable from both directions, never mirrored) */
const projSign = (g: THREE.Group, b: Batch, name: SignName, x: number, y: number, z: number, w: number, glow: number) => {
  const h = w * signAR(name), tex = signTex(name);
  b.add(boxAt(x, y, z, w + 0.12, h + 0.12, 0.1), M.pole());
  g.add(signPlane(tex, w, h, V(x, y, z + 0.056), 0, glow));
  g.add(signPlane(tex, w, h, V(x, y, z - 0.056), Math.PI, glow));
};
/** a wall sign (one face) by width, the plane `out` m in front of the wall */
const wallSign = (g: THREE.Group, name: SignName, w: number, pos: THREE.Vector3, yaw: number, glow = 1.0) =>
  g.add(signPlane(signTex(name), w, w * signAR(name), pos, yaw, glow));

/** a wall clock: face sign + hour / minute / second hands that the world turns every frame */
const clock = (g: THREE.Group, h: SetHandles, set: SetName, pos: THREE.Vector3, yaw: number, d = 0.36, h0 = 21.6) => {
  const grp = new THREE.Group(); grp.position.copy(pos); grp.rotation.y = yaw; g.add(grp);
  grp.add(signPlane(signTex("clock"), d, d, V(0, 0, 0), 0, 1.0));
  const hand = (len: number, w: number, col: string, z: number) => {
    const pivot = new THREE.Group(); pivot.position.z = z;
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, len, 0.006).translate(0, len * 0.38, 0), unlit("hand" + col, () => ({ color: new THREE.Color(col) })));
    m.layers.set(NOINK); pivot.add(m); grp.add(pivot); return pivot;
  };
  const hour = hand(d * 0.26, d * 0.045, "#1d1d28", 0.006), min = hand(d * 0.38, d * 0.03, "#1d1d28", 0.01), sec = hand(d * 0.42, d * 0.012, "#d4373b", 0.014);
  h.clocks.push({ set, hour, min, sec, h0 });
};
const tree = (b: Batch, x: number, z: number, h: number, k: number) => {
  b.add(cylAt(x, 0, z, 0.12, h * 0.55, 8, 0.09), M.bark());
  for (const [dx, dy, dz, r] of [[0, 0.62, 0, 0.36], [0.22, 0.5, 0.1, 0.27], [-0.2, 0.52, -0.08, 0.28], [0.05, 0.78, -0.05, 0.25]])
    b.add(new THREE.SphereGeometry(r * h, 12, 9).translate(x + dx * h, dy * h, z + dz * h), M.leaf(k));
};
/** a potted plant */
const plant = (b: Batch, x: number, y: number, z: number, s = 1) => {
  b.add(cylAt(x, y, z, 0.13 * s, 0.26 * s, 12, 0.16 * s), lam("pot", () => ({ color: "#b5653f" })));
  for (let i = 0; i < 4; i++) b.add(new THREE.SphereGeometry(0.15 * s, 10, 8).translate(x + 0.08 * s * Math.sin(i * 2.1), y + (0.38 + 0.1 * i) * s, z + 0.08 * s * Math.cos(i * 2.1)), M.leaf(i));
};
/** a solid box that is also registered as an obstacle */
const solid = (b: Batch, h: SetHandles, set: SetName, min: V3, max: V3, mat: THREE.Material, what: string) => {
  b.add(boxGeo(V(...min), V(...max), 0, true), mat);
  h.obstacles[set].push({ min, max, what });
};

// ---------------- street ----------------
function buildStreet(g: THREE.Group, h: SetHandles) {
  const b = new Batch(), O = h.obstacles.street;
  b.add(floorQuad(-4, 4, -90, 40, 0, 8), M.asphalt());
  for (let z = -88; z < 38; z += 6) b.add(floorQuad(-0.07, 0.07, z, z + 3, 0.006, 1), M.white());
  for (const s of [-1, 1]) b.add(floorQuad(s > 0 ? 3.75 : -3.85, s > 0 ? 3.85 : -3.75, -90, 40, 0.006, 1), M.white());
  for (let x = -3.6; x < 3.6; x += 0.9) b.add(floorQuad(x, x + 0.45, -17, -13, 0.007, 1), M.white());
  for (const s of [-1, 1]) {
    const x0 = s > 0 ? 4 : -7, x1 = s > 0 ? 7 : -4;
    b.add(boxGeo(V(x0, 0, -90), V(x1, 0.14, 40), 0), M.walk());
    b.add(floorQuad(x0, x1, -90, 40, 0.141, 2), M.walk());
    b.add(floorQuad(s * 5.1 - 0.15, s * 5.1 + 0.15, -90, 40, 0.143, 0.3), M.tactile());   // 点字ブロック
    b.add(boxGeo(V(s > 0 ? 3.95 : -4.05, 0, -90), V(s > 0 ? 4.05 : -3.95, 0.16, 40)), M.curb());
  }
  // facades: left side faces +x at x = -7, right side faces -x at x = 7 (painted shopfronts, lit windows at night)
  const walls = ["#d9c7a8", "#c9b8c9", "#b9c4cf", "#e0d2b0", "#c7a38a", "#d4d8c8", "#bfb2a0"];
  const shops = ["#c8282e", "#2a3f8f", "#2f7a4f", "#e8a92a", "#7a2a8c", "#1f6fd0"];
  let k = 0;
  for (const s of [-1, 1]) {
    let z = 32;
    while (z > -86) {
      const w = 7 + ((k * 37) % 6), hgt = 10 + ((k * 53) % 16), d = 10, z0 = z - w, xf = s * 7;
      const key = `b${k}`, wall = walls[k % walls.length];
      const front = lam("jpf" + key, () => ({ map: P.jpFacade(key, w, hgt, wall, 101 + k, shops[k % shops.length]) }));
      b.add(boxGeo(V(s > 0 ? 7 : -7 - d, 0, z0), V(s > 0 ? 7 + d : -7, hgt, z)), lam("jps" + wall, () => ({ color: wall })));
      b.add(uvFull(s > 0 ? wallQuad(xf - 0.01, z0, xf - 0.01, z, 0, hgt, 1) : wallQuad(xf + 0.01, z, xf + 0.01, z0, 0, hgt, 1)), front);
      b.add(boxGeo(V(s > 0 ? 7 : -7 - d, hgt, z0), V(s > 0 ? 7 + d : -7, hgt + 0.6, z)), lam("parapet", () => ({ color: "#9a9aa4" })));
      if (k % 3 === 0) b.add(boxAt(s * (7 + d / 2), hgt + 1.2, z0 + w / 2, 2, 1.4, 2), M.concrete());
      const nm = new THREE.Mesh(new THREE.PlaneGeometry(w, hgt), unlit("jpn" + key, () => ({ map: P.jpFacadeNight(key, w, hgt, 101 + k), color: new THREE.Color(2.1, 2.0, 1.8), alphaTest: 0.5 })));
      nm.position.set(xf - s * 0.03, hgt / 2, z0 + w / 2); nm.rotation.y = -s * Math.PI / 2;
      g.add(nm); h.nightOnly.push(nm);
      z -= w + 0.4; k++;
    }
  }
  for (const [zf, dir] of [[-92, 1], [44, -1]] as const) {
    const key = `end${dir}`, w = 30, hgt = 22;
    b.add(uvFull(dir > 0 ? wallQuad(-15, zf, 15, zf, 0, hgt, 1) : wallQuad(15, zf, -15, zf, 0, hgt, 1)), lam("jpf" + key, () => ({ map: P.jpFacade(key, w, hgt, "#cdb9a5", 7 + dir, "#c8282e") })));
    const nm = new THREE.Mesh(new THREE.PlaneGeometry(w, hgt), unlit("jpn" + key, () => ({ map: P.jpFacadeNight(key, w, hgt, 7 + dir), color: new THREE.Color(2.1, 2.0, 1.8), alphaTest: 0.5 })));
    nm.position.set(0, hgt / 2, zf + dir * 0.03); nm.rotation.y = dir > 0 ? 0 : Math.PI;
    g.add(nm); h.nightOnly.push(nm);
  }
  // neon / shop signs (both faces readable), the コンビニ with its bright shopfront, red 居酒屋 lanterns
  projSign(g, b, "ramen", -5.9, 4.0, -6, 2.0, 1.7);
  projSign(g, b, "izakaya", -5.9, 5.2, -19, 2.0, 1.7);
  projSign(g, b, "karaoke", -5.9, 4.4, -33, 2.2, 1.7);
  projSign(g, b, "pharmacy", 5.9, 3.8, -13, 1.9, 1.6);
  projSign(g, b, "nakasu", 5.9, 6.2, -27, 2.4, 1.7);
  projSign(g, b, "ramen", 5.9, 4.2, 14, 1.9, 1.7);
  wallSign(g, "conbini", 3.2, V(6.93, 3.0, -2.0), -Math.PI / 2, 1.6);
  const shopGlow = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 2.3), glowMat("#e8fff2", 1.9)); shopGlow.position.set(6.95, 1.3, -2.0); shopGlow.rotation.y = -Math.PI / 2; g.add(shopGlow); h.nightOnly.push(shopGlow);
  for (const z of [-17.6, -18.4, -19.6, -20.4]) {
    const lan = new THREE.Mesh(new THREE.SphereGeometry(0.22, 14, 10).scale(1, 1.35, 1), glowMat("#ff4a3a", 2.4)); lan.position.set(-6.8, 2.6, z); g.add(lan);
    b.add(cylAt(-6.8, 2.86, z, 0.01, 0.2, 4), M.black());
  }
  // wet road: soft coloured light pools under the signs and lamps (additive, never inked)
  const pools: [number, number, string, number][] = [[-3.2, -6, "#ff5a4a", 3], [-3.3, -19, "#5a7aff", 3], [3.3, -13, "#4aff9a", 2.6], [3.4, -2, "#d8fff0", 4], [3.0, -27, "#ffd35a", 3], [-3.0, -33, "#ff8af0", 3]];
  for (const [x, z, c, s] of pools) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(s * 0.6, s * 1.8).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: P.lightPool(), color: new THREE.Color(c).multiplyScalar(0.55), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    m.position.set(x, 0.012, z); m.layers.set(NOINK); g.add(m); h.nightOnly.push(m);
  }
  // street lamps (night: glowing heads + halos + a light pool), utility poles + wires, vending machines, planters, trees
  for (const s of [-1, 1]) for (let z = 26 - (s > 0 ? 7 : 0); z > -86; z -= 14) {
    const x = s * 4.45;
    b.add(cylAt(x, 0.14, z, 0.07, 5.6, 10, 0.05), M.pole());
    O.push({ min: [x - 0.12, 0, z - 0.12], max: [x + 0.12, 5.8, z + 0.12], what: "lamp post" });
    b.add(boxAt(x - s * 0.55, 5.72, z, 1.2, 0.08, 0.08), M.pole());
    const head = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.08, 0.26), lampMat(3.4)); head.position.set(x - s * 1.05, 5.66, z); g.add(head);
    const hs = new THREE.Sprite(haloMat("#ffd9a0", 0.9)); hs.position.set(x - s * 1.05, 5.55, z); hs.scale.setScalar(2.6); hs.layers.set(NOINK); g.add(hs); h.nightOnly.push(hs);
    const pool = new THREE.Mesh(new THREE.CircleGeometry(2.2, 24).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: P.lightPool(), color: new THREE.Color(0.5, 0.42, 0.3), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    pool.position.set(x - s * 1.05, 0.011, z); pool.layers.set(NOINK); g.add(pool); h.nightOnly.push(pool);
  }
  const poles: V3[] = [];
  for (const s of [-1, 1]) for (let z = 20; z > -86; z -= 21) {
    const x = s * 6.75; poles.push([x, 0, z]);
    b.add(cylAt(x, 0.14, z, 0.16, 9, 12, 0.12), M.concrete()); b.add(boxAt(x, 8.4, z, 1.6, 0.12, 0.12), M.pole()); b.add(cylAt(x + 0.5, 8.1, z, 0.16, 0.5, 10), M.pole());
    O.push({ min: [x - 0.2, 0, z - 0.2], max: [x + 0.2, 9.2, z + 0.2], what: "utility pole" });
  }
  for (let i = 0; i + 1 < poles.length; i++) {
    const a = poles[i], c = poles[i + 1];
    if (a[0] !== c[0]) continue;
    for (const dx of [-0.7, 0, 0.7]) {
      const p0 = V(a[0] + dx, 8.45, a[2]), p1 = V(c[0] + dx, 8.45, c[2]);
      const pts = Array.from({ length: 9 }, (_, j) => { const u = j / 8; return p0.clone().lerp(p1, u).add(V(0, -0.55 * 4 * u * (1 - u), 0)); });
      b.add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 16, 0.018, 4), M.black());
    }
  }
  // wires across the street between facing poles (the dense overhead web of a Japanese street)
  for (let z = 20; z > -86; z -= 21) {
    const pts = Array.from({ length: 9 }, (_, j) => { const u = j / 8; return V(-6.75 + 13.5 * u, 8.2 - 0.7 * 4 * u * (1 - u), z); });
    b.add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 16, 0.016, 4), M.black());
  }
  for (const [x, z] of [[-6.55, 3.6], [-6.55, 4.6], [6.55, -6.0]] as const) {
    const sgn = x < 0 ? 1 : -1;
    solid(b, h, "street", [x - 0.45, 0.14, z - 0.45], [x + 0.35, 2.0, z + 0.45], lam("vendBody", () => ({ color: "#e9ecf0" })), "vending machine");
    g.add(signPlane(signTex("vending"), 0.78, 1.56, V(x + sgn * 0.37, 1.05, z), sgn * Math.PI / 2, 1.25));
  }
  for (const [x, z] of [[5.9, 8], [-5.9, -11], [5.9, -22], [-5.9, 12]] as const) {
    solid(b, h, "street", [x - 0.45, 0.14, z - 0.8], [x + 0.45, 0.64, z + 0.8], lam("planter", () => ({ color: "#8a7a6a" })), "planter");
    for (let j = 0; j < 3; j++) b.add(new THREE.SphereGeometry(0.42, 12, 9).translate(x + (j - 1) * 0.08, 0.95, z + (j - 1) * 0.45), M.leaf(j));
  }
  // trees stand at the BACK of the sidewalk (x = +-6.3): canopies stay clear of the road and the patrol car
  for (const [x, z] of [[-6.3, 20], [6.3, -40], [-6.3, -50], [6.3, 26]] as const) {
    tree(b, x, z, 4.6, (x * 3) | 0);
    O.push({ min: [x - 1.7, 0.1, z - 1.7], max: [x + 1.7, 4.6, z + 1.7], what: "tree" });
  }
  b.build(g);
  // the skyline behind the street buildings: instanced towers, hundreds of lit windows, roof beacons
  h.cities.street = new City(g, { c: [0, -25], r0: 26, r1: 300, n: 120, hMin: 30, hMax: 110, seed: 11, keep: (x) => Math.abs(x) > 22 });
  h.grids.push(h.cities.street.windows);
  // commuters in suits on both sidewalks (+ a few waiting by the コンビニ and the vending machines)
  h.crowd = new CrowdSystem(g, [
    ...sidewalkAgents({ x0: 4.5, x1: 6.2, z0: -60, z1: 22, y: 0.141, n: 30, seed: 3 }),
    ...sidewalkAgents({ x0: -6.2, x1: -4.5, z0: -60, z1: 22, y: 0.141, n: 30, seed: 7 }),
    { x: 6.1, z: -0.6, y: 0.141, stand: true, variant: 2 }, { x: 5.9, z: -3.4, y: 0.141, stand: true, variant: 4 },
    { x: -5.9, z: 5.4, y: 0.141, stand: true, variant: 1 }, { x: -6.0, z: -17.5, y: 0.141, stand: true, variant: 5 },
  ], L_CROWD);
  // the patrol car パトカー (posed per shot)
  h.car = buildPatrolCar({ door: signTex("carDoor"), rear: signTex("carRear") });
  g.add(h.car.group);
}

// ---------------- interiors: walls with cutaway ----------------
const addWall = (g: THREE.Group, h: SetHandles, set: SetName, geo: THREE.BufferGeometry, mat: THREE.Material, n: THREE.Vector3, p: THREE.Vector3, extra: THREE.Object3D[] = []) => {
  const grp = new THREE.Group();
  grp.add(mesh(geo, mat));
  for (const e of extra) grp.add(e);
  g.add(grp); h.walls[set].push({ mesh: grp, p, n });
};
/** a wall plane x0..x1 at z (facing `facing` = +1: +z, -1: -z) with a rectangular hole [a, c] x [y0, y1] */
const holedWallZ = (z: number, x0: number, x1: number, y0: number, y1: number, hole: [number, number, number, number], facing: 1 | -1, tile = 1.2) => {
  const [a, c, hy0, hy1] = hole, out: THREE.BufferGeometry[] = [];
  const W = (xa: number, xb: number, ya: number, yb: number) => {
    if (xb - xa < 1e-3 || yb - ya < 1e-3) return; // no degenerate quads
    out.push(facing > 0 ? wallQuad(xa, z, xb, z, ya, yb, tile) : wallQuad(xb, z, xa, z, ya, yb, tile));
  };
  W(x0, a, y0, y1); W(c, x1, y0, y1); W(a, c, y0, hy0); W(a, c, hy1, y1);
  return out;
};
/** the four reveal faces of a hole through a wall between z0 and z1 */
const reveal = (b: Batch, mat: THREE.Material, hole: [number, number, number, number], z0: number, z1: number) => {
  const [a, c, y0, y1] = hole;
  b.add(wallQuad(a, z1, a, z0, y0, y1, 1), mat); b.add(wallQuad(c, z0, c, z1, y0, y1, 1), mat);
  b.add(quad(V(a, y1, z0), V(c, y1, z0), V(c, y1, z1), V(a, y1, z1)), mat);
  if (y0 > 0.01) b.add(quad(V(a, y0, z1), V(c, y0, z1), V(c, y0, z0), V(a, y0, z0)), mat);
};

/** a corridor bay texture: steel door + meter box + name plate, door at u 0.625-0.903 of a 3.6 m bay */
const corridorBay = () => {
  const c = document.createElement("canvas"); c.width = 512; c.height = 512;
  const g = c.getContext("2d")!;
  g.fillStyle = "#cfc4b2"; g.fillRect(0, 0, 512, 512);
  g.fillStyle = "#5d6f86"; g.fillRect(320, 92, 142, 420); g.strokeStyle = "rgba(20,30,45,0.6)"; g.lineWidth = 6; g.strokeRect(332, 104, 118, 396);
  g.fillStyle = "#c9ccd2"; g.fillRect(338, 300, 22, 10);
  g.fillStyle = "#e9e4d8"; g.fillRect(70, 160, 130, 190); g.strokeStyle = "#8d949c"; g.lineWidth = 6; g.strokeRect(70, 160, 130, 190);
  g.fillStyle = "#f6f2e8"; g.fillRect(470, 220, 30, 18);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = THREE.RepeatWrapping; return t;
};

function buildApt(g: THREE.Group, h: SetHandles) {
  const X0 = -1.7, X1 = 1.7, Z0 = -3.6, Z1 = 3.2, H = 2.45, TH = 0.14, ZW = Z0 - TH, ZC = Z1 + TH, CORR = 1.5, FLOOR = 3.0;
  const BX0 = -14, BX1 = 14, GY = -21, TOP = 9.4;
  const WIN: [number, number, number, number] = [-0.95, 0.95, 0.8, 2.1], DOOR: [number, number, number, number] = [0.46, 1.44, 0, 2.05];
  const b = new Batch(), O = h.obstacles.apt;
  const wp = lam("aptWall", () => ({ map: P.rep(P.wallpaper("apt", "#efe2c8", "rgba(214,190,150,0.35)"), 1, 1) }));
  const base = lam("baseboard", () => ({ color: "#8a5a3a" }));
  const tile = lam("aptTile", () => ({ map: P.aptTile() }));
  b.add(floorQuad(X0, X1, Z0, 2.3, 0, 2), lam("aptFloor", () => ({ map: P.woodFloor() })));
  b.add(floorQuad(X0, X1, 2.3, Z1, 0.0, 0.5), lam("genkanTile", () => ({ map: P.sidewalk() })));
  b.add(boxGeo(V(X0, 0, 2.28), V(X1, 0.06, 2.34)), base);
  // ---- interior walls (cutaway) ----
  addWall(g, h, "apt", wallQuad(X0, Z1, X0, Z0, 0, H, 1.2), wp, V(1, 0, 0), V(X0, 0, 0), [mesh(boxGeo(V(X0, 0, Z0), V(X0 + 0.03, 0.08, Z1)), base)]);
  addWall(g, h, "apt", wallQuad(X1, Z0, X1, Z1, 0, H, 1.2), wp, V(-1, 0, 0), V(X1, 0, 0), [mesh(boxGeo(V(X1 - 0.03, 0, Z0), V(X1, 0.08, Z1)), base)]);
  const back = new THREE.Group();
  for (const q of holedWallZ(Z0, X0, X1, 0, H, WIN, 1)) back.add(mesh(q, wp));
  g.add(back); h.walls.apt.push({ mesh: back, p: V(0, 0, Z0), n: V(0, 0, 1) });
  const front = new THREE.Group();
  for (const q of holedWallZ(Z1, X0, X1, 0, H, DOOR, -1)) front.add(mesh(q, wp));
  g.add(front); h.walls.apt.push({ mesh: front, p: V(0, 0, Z1), n: V(0, 0, -1) });
  addWall(g, h, "apt", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceil", () => ({ color: "#f4efe4" })), V(0, -1, 0), V(0, H, 0));
  // ---- window: aluminium frame (left pane slid open over the right: the lens flies out through the right half) ----
  const alu = M.alu();
  for (const [a, c, y0, y1] of [[-0.97, 0.97, 0.78, 0.84], [-0.97, 0.97, 2.08, 2.14], [-0.97, -0.91, 0.78, 2.14], [0.91, 0.97, 0.78, 2.14], [-0.97, -0.03, 0.84, 0.88], [-0.06, -0.01, 0.84, 2.08]] as const)
    b.add(boxGeo(V(a, y0, Z0 - 0.07), V(c, y1, Z0 - 0.02)), alu);
  b.add(wallQuad(-0.9, Z0 - 0.05, -0.06, Z0 - 0.05, 0.88, 2.06, 1), phong("aptGlass", () => ({ color: "#2b3a5a", specular: "#cfe0ff", shininess: 110, transparent: true, opacity: 0.35 })));
  b.add(boxGeo(V(-1.0, 0.74, Z0), V(1.0, 0.8, Z0 + 0.14)), lam("sill", () => ({ color: "#efe7d8" })));
  reveal(b, lam("reveal", () => ({ color: "#d9cfbe" })), WIN, ZW, Z0);
  const cur = lam("curtain", () => ({ map: P.curtain("apt", "#3a6fb0"), side: THREE.DoubleSide }));
  for (const s of [-1, 1]) b.add(wallQuad(s < 0 ? -1.5 : 1.0, Z0 + 0.12, s < 0 ? -0.95 : 1.5, Z0 + 0.12, 0.55, 2.3, 0.6), cur);
  b.add(cylAt(0, 2.3, Z0 + 0.12, 0.02, 0.02, 6).rotateZ(Math.PI / 2), alu);
  for (const [x, c] of [[-0.7, "#5aa64c"], [-0.45, "#e86e78"]] as const) { b.add(cylAt(x, 0.8, Z0 + 0.07, 0.05, 0.08, 10), lam("potS", () => ({ color: "#b5653f" }))); b.add(new THREE.SphereGeometry(0.06, 10, 8).translate(x, 0.93, Z0 + 0.07), lam("bloom" + c, () => ({ color: c }))); }
  // ---- ceiling lamp ----
  const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.06, 24), lampMat(2.6)); lamp.position.set(0, H - 0.04, -0.6); g.add(lamp);
  // ---- kitchenette: fridge, counter (cabinet doors), sink, hob + kettle, rice cooker, dish rack, knife block ----
  const cab = lam("cabinet", () => ({ map: P.cabinet() }));
  solid(b, h, "apt", [X0, 0, 0.0], [X0 + 0.62, 1.35, 0.62], phong("fridge", () => ({ color: "#eef0f2", specular: "#ffffff", shininess: 40 })), "fridge");
  b.add(boxAt(X0 + 0.64, 0.95, 0.5, 0.03, 0.5, 0.04), M.steel());
  b.add(cylAt(X0 + 0.3, 1.35, 0.3, 0.12, 0.2, 14), lam("microwaveish", () => ({ color: "#d9dde2" })));
  solid(b, h, "apt", [X0, 0, 0.68], [X0 + 0.6, 0.86, 2.26], lam("counterBody", () => ({ color: "#efe7d8" })), "counter");
  b.add(uvFull(wallQuad(X0 + 0.601, 2.26, X0 + 0.601, 0.68, 0.06, 0.82, 1)), cab);
  b.add(boxGeo(V(X0, 0.86, 0.66), V(X0 + 0.64, 0.9, 2.28)), M.steel());
  b.add(boxGeo(V(X0 + 0.1, 0.84, 0.9), V(X0 + 0.5, 0.905, 1.35)), lam("sinkIn", () => ({ color: "#6f7680" })));
  b.add(cylAt(X0 + 0.12, 0.9, 1.12, 0.02, 0.3, 8), M.steel());
  for (const z of [1.65, 1.98]) b.add(cylAt(X0 + 0.32, 0.9, z, 0.12, 0.012, 18), M.black());
  b.add(cylAt(X0 + 0.32, 0.912, 1.65, 0.09, 0.14, 14, 0.07), M.steel());
  b.add(cylAt(X0 + 0.25, 0.9, 0.78, 0.1, 0.18, 14), lam("riceCooker", () => ({ color: "#f4f1ea" })));
  b.add(boxGeo(V(X0 + 0.38, 0.9, 2.02), V(X0 + 0.52, 1.12, 2.14)), M.woodDark());
  for (const dz of [0.06, 0.095]) b.add(cylAt(X0 + 0.45, 1.12, 2.02 + dz, 0.014, 0.11, 6), M.black());
  b.add(boxGeo(V(X0, 1.55, 0.68), V(X0 + 0.34, 2.25, 2.26)), lam("wallCab", () => ({ color: "#e7dcc6" })));
  b.add(uvFull(wallQuad(X0 + 0.341, 2.26, X0 + 0.341, 0.68, 1.55, 2.25, 1)), cab);
  // the kitchen knife in the block (posed per shot: 0 in the block .. 1 pulled up): 3D for the ECU swoop
  const knife = new THREE.Group(), kb = new Batch();
  kb.add(new THREE.BoxGeometry(0.03, 0.12, 0.03).translate(0, 0.06, 0), M.black());
  kb.add(new THREE.BoxGeometry(0.006, 0.22, 0.045).translate(0, -0.11, 0.008), phong("blade", () => ({ color: "#dfe6ee", specular: "#ffffff", shininess: 140 })));
  kb.build(knife); knife.position.set(X0 + 0.45, 1.12, 2.045); g.add(knife); h.knife3d = knife;
  // ---- bed, desk (laptop, mug, papers, desk lamp), bookshelf, TV board, low table + rug + cushions ----
  solid(b, h, "apt", [0.62, 0, Z0 + 0.05], [X1, 0.3, -1.45], M.woodDark(), "bed");
  b.add(boxGeo(V(0.66, 0.3, Z0 + 0.08), V(X1 - 0.02, 0.46, -1.5)), lam("mattress", () => ({ color: "#f3efe6" })));
  b.add(boxGeo(V(0.64, 0.46, -2.9), V(X1, 0.53, -1.45)), lam("blanket", () => ({ map: P.blanket() })));
  b.add(boxGeo(V(0.8, 0.46, Z0 + 0.12), V(1.55, 0.6, Z0 + 0.5)), lam("pillow", () => ({ color: "#ffffff" })));
  solid(b, h, "apt", [1.15, 0.7, -1.25], [X1, 0.75, -0.3], M.wood(), "desk");
  for (const z of [-1.22, -0.33]) b.add(boxGeo(V(1.18, 0, z - 0.02), V(1.22, 0.7, z + 0.02)), M.wood());
  b.add(boxGeo(V(1.3, 0.75, -1.0), V(1.62, 0.77, -0.62)), M.black());
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.2), glowMat("#9fd4ff", 1.3)); screen.position.set(1.6, 0.9, -0.81); screen.rotation.set(0, -Math.PI / 2, -0.25); g.add(screen);
  b.add(boxGeo(V(1.6, 0.77, -1.0), V(1.62, 0.98, -0.62)), M.black());
  b.add(cylAt(1.28, 0.75, -0.45, 0.04, 0.09, 12), lam("mug#d4373b", () => ({ color: "#d4373b" })));
  for (let i = 0; i < 3; i++) b.add(boxGeo(V(1.3 - i * 0.01, 0.75 + i * 0.012, -1.22 + i * 0.01), V(1.55 - i * 0.01, 0.762 + i * 0.012, -1.05 + i * 0.01)), M.paper());
  b.add(cylAt(1.55, 0.75, -1.2, 0.012, 0.32, 8), M.steel());
  const bulb = new THREE.Mesh(new THREE.ConeGeometry(0.08, 0.1, 14, 1, true), lampMat(3)); bulb.position.set(1.5, 1.08, -1.15); g.add(bulb);
  solid(b, h, "apt", [X0, 0, -2.25], [X0 + 0.32, 1.85, -1.2], M.woodDark(), "bookshelf");
  b.add(uvFull(wallQuad(X0 + 0.321, -1.2, X0 + 0.321, -2.25, 0.05, 1.8, 1)), lam("books", () => ({ map: P.books() })));
  solid(b, h, "apt", [X0 + 0.03, 0, Z0 + 0.05], [-1.0, 0.42, Z0 + 0.45], M.woodDark(), "tv board");
  b.add(boxGeo(V(-1.6, 0.42, Z0 + 0.18), V(-1.05, 0.78, Z0 + 0.22)), M.black());
  const tv = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.31), glowMat("#6fa8ff", 1.15)); tv.position.set(-1.325, 0.6, Z0 + 0.225); g.add(tv);
  plant(b, -1.45, 0, 2.05);
  b.add(floorQuad(-0.85, 0.75, -2.1, -0.6, 0.004, 1.6), lam("rug", () => ({ map: P.blanket() })));
  solid(b, h, "apt", [-0.55, 0.3, -1.75], [0.45, 0.36, -0.95], M.wood(), "low table");
  for (const [x, z] of [[-0.5, -1.7], [0.4, -1.7], [-0.5, -1.0], [0.4, -1.0]] as const) b.add(boxGeo(V(x - 0.03, 0, z - 0.03), V(x + 0.03, 0.3, z + 0.03)), M.wood());
  for (const [x, z, c] of [[-0.2, -1.4, "#d4373b"], [0.15, -1.25, "#f1ece0"]] as const) b.add(cylAt(x, 0.36, z, 0.045, 0.1, 12), lam("mug" + c, () => ({ color: c })));
  for (const [x, z] of [[-0.05, -2.15], [-0.05, -0.55]] as const) b.add(boxGeo(V(x - 0.25, 0, z - 0.25), V(x + 0.25, 0.08, z + 0.25)), lam("cushion", () => ({ color: "#5a8f5a" })));
  b.add(cylAt(-1.4, 0, -0.8, 0.12, 0.3, 12, 0.14), lam("bin", () => ({ color: "#8d949c" })));
  // genkan: shoes, umbrella, coat hook with a jacket
  for (const [x, c] of [[0.6, "#2a2220"], [0.85, "#c8473f"], [1.1, "#2a2220"]] as const) b.add(boxGeo(V(x, 0, 2.6), V(x + 0.11, 0.09, 2.88)), lam("shoe" + c, () => ({ color: c })));
  b.add(cylAt(-1.3, 0, 2.9, 0.015, 0.85, 6), lam("umbrella", () => ({ color: "#2f5f9a" })));
  b.add(boxAt(-0.6, 1.7, Z1 - 0.06, 0.5, 0.05, 0.06), M.woodDark());
  b.add(boxGeo(V(-0.8, 1.05, Z1 - 0.14), V(-0.4, 1.68, Z1 - 0.06)), lam("coat", () => ({ color: "#36507a" })));
  // wall pieces: clock with moving hands, 11月 calendar, 誠実 scroll, certificate, poster
  clock(g, h, "apt", V(X1 - 0.012, 1.95, -0.78), -Math.PI / 2, 0.36, 21.6);
  wallSign(g, "cal1", 0.42, V(X1 - 0.012, 1.55, 0.15), -Math.PI / 2, 0.95);
  wallSign(g, "seijitsu", 0.34, V(X0 + 0.012, 1.5, -0.55), Math.PI / 2, 0.95);
  wallSign(g, "certificate", 0.5, V(X1 - 0.012, 1.62, 0.85), -Math.PI / 2, 0.95);
  const poster = new THREE.Mesh(new THREE.PlaneGeometry(0.7, 0.52), lam("himalaya", () => ({ map: P.himalaya() }))); poster.position.set(X0 + 0.012, 1.62, 0.9 - 0.62); poster.rotation.y = Math.PI / 2; g.add(poster);
  // the residence card on the low table (scene 3 ECU; shown per shot): face up, text reads from the +z side
  const card = new THREE.Group();
  card.add(mesh(new THREE.BoxGeometry(0.17, 0.004, 0.107), lam("cardEdge", () => ({ color: "#e9eef6" }))));
  const cf = signPlane(signTex("zairyu"), 0.165, 0.103, V(0, 0.0025, 0), 0, 1.0); cf.rotation.set(-Math.PI / 2, 0, 0); card.add(cf);
  card.position.set(0.05, 0.362, -1.32); card.rotation.y = 0.12; g.add(card); h.card3d = card;
  // ---- the entrance door (opens OUT into the corridor, posed per shot) + reveal ----
  reveal(b, lam("reveal", () => ({ color: "#d9cfbe" })), DOOR, Z1, ZC);
  const door = new THREE.Group(), leaf = new THREE.Mesh(new THREE.BoxGeometry(0.98, 2.03, 0.05), lam("steelDoor", () => ({ map: P.steelDoor() })));
  leaf.position.set(-0.49, 1.015, 0); leaf.castShadow = true; door.add(leaf); door.position.set(1.44, 0, ZC - 0.03); g.add(door); h.aptDoor = door;
  b.build(g);
  // ---- the building, outside: window facade with balconies (camera side of the pull-out); no shadow casting ----
  const bx = new Batch();
  const fac = holedWallZ(ZW, BX0, BX1, GY, TOP, WIN, -1, 2.0);
  for (const q of fac) bx.add(q, tile);
  for (let f = -7; f <= 2; f++) {
    const y = f * FLOOR;
    bx.add(boxGeo(V(BX0, y - 0.22, ZW - 1.3), V(BX1, y, ZW), 0, true), lam("slab", () => ({ color: "#bdb3a3" })));
    bx.add(boxGeo(V(BX0, y, ZW - 1.32), V(BX1, y + 1.0, ZW - 1.26), 0, true), lam("rail", () => ({ color: "#9fb0c2" })));
    bx.add(boxGeo(V(BX0, y + 1.0, ZW - 1.34), V(BX1, y + 1.06, ZW - 1.24), 0, true), alu);
    for (let x = -12.6; x <= 12.6; x += 3.6) bx.add(boxGeo(V(x - 0.04, y, ZW - 1.3), V(x + 0.04, y + 2.4, ZW)), lam("partition", () => ({ color: "#e9e4d8" })));
  }
  // hero balcony: AC outdoor unit, laundry pole with towels, a stool
  bx.add(boxGeo(V(-1.6, 0, ZW - 0.7), V(-0.9, 0.55, ZW - 0.1)), lam("acUnit", () => ({ color: "#e4e6ea" })));
  bx.add(cylAt(-1.25, 0.12, ZW - 0.42, 0.16, 0.02, 18).rotateX(Math.PI / 2).translate(0, 0, 0), M.frame());
  // (left half only: the pull-out flies through the open right half of the window, x ~ 0.45)
  bx.add(new THREE.CylinderGeometry(0.015, 0.015, 1.6, 6).rotateZ(Math.PI / 2).translate(-0.95, 1.9, ZW - 1.1), alu);
  for (const [x, c] of [[-1.72, "#f1ece0"], [-1.22, "#e8a13a"], [-0.72, "#7ab0e0"]] as const) bx.add(boxGeo(V(x, 1.35, ZW - 1.12), V(x + 0.45, 1.88, ZW - 1.08)), lam("towel" + c, () => ({ color: c })));
  bx.build(g, false);
  // neighbours' windows: seen from outside (-z) the facade runs toward -x, so the grid starts at x = +12.6
  h.grids.push(new WindowGrid(g, [{ o: [12.6, GY - 0.2, ZW], right: [-1, 0], n: [0, -1], w: 25.2, h: 30, floor: FLOOR, bay: 3.6, lit: 0.62, seed: 5, skip: (c, r) => c === 3 && r === 7 }], { glow: 2.2, size: [0.55, 0.43] }));
  // ---- the building, outside: corridor side (open-air 外廊下 with the 305号室 door, parapets, ceiling lights) ----
  const b2 = new Batch();
  const bay = corridorBay(); bay.repeat.set(7, 1);
  const bayMat = lam("corrBay", () => ({ map: bay }));
  for (let f = -7; f <= 2; f++) {
    const y = f * FLOOR;
    b2.add(boxGeo(V(BX0, y - 0.25, ZC), V(BX1, y, ZC + CORR + 0.12), 0, true), lam("slab", () => ({ color: "#bdb3a3" })));
    b2.add(boxGeo(V(BX0, y, ZC + CORR), V(BX1, y + 1.1, ZC + CORR + 0.12), 0, true), tile);
    if (f !== 0) b2.add(wallQuad(BX0, ZC, BX1, ZC, y, y + FLOOR - 0.25, 1), bayMat);
    for (let x = -12; x <= 12; x += 4) { const l = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.05, 0.14), lampMat(2.4)); l.position.set(x, y + FLOOR - 0.28, ZC + 0.6); g.add(l); }
    b2.add(floorQuad(BX0, BX1, ZC, ZC + CORR, y + 0.002, 1.5), lam("corrFloor", () => ({ map: P.lino() })));
  }
  // hero floor corridor wall: neighbours' doors (painted bays) + the real opening of 305
  const heroWall = new THREE.Group();
  for (const q of holedWallZ(ZC, BX0, BX1, 0, FLOOR - 0.25, DOOR, 1, 1.5)) heroWall.add(mesh(q, lam("corrWall", () => ({ color: "#cfc4b2" }))));
  g.add(heroWall);
  for (const x0 of [-12.6, -9, -5.4, -1.8, 1.8, 5.4, 9]) {
    if (x0 === -1.8) continue;
    const q = wallQuad(x0, ZC + 0.005, x0 + 3.6, ZC + 0.005, 0, FLOOR - 0.25, 1); uvFull(q);
    b2.add(q, lam("corrBay1", () => ({ map: corridorBay() })));
  }
  b2.add(boxGeo(V(0.38, 0, ZC), V(0.46, 2.12, ZC + 0.04)), M.frame()); b2.add(boxGeo(V(1.44, 0, ZC), V(1.52, 2.12, ZC + 0.04)), M.frame());
  b2.add(boxGeo(V(0.38, 2.05, ZC), V(1.52, 2.12, ZC + 0.04)), M.frame());
  wallSign(g, "room305", 0.34, V(-0.05, 1.6, ZC + 0.012), 0, 1.0);
  b2.add(boxGeo(V(-0.6, 1.0, ZC), V(-0.2, 1.3, ZC + 0.12)), lam("meter", () => ({ color: "#e9e4d8" })));
  plant(b2, 2.2, 0, ZC + 0.4, 1.2);
  b2.add(cylAt(-2.2, 0, ZC + 0.35, 0.1, 0.5, 10), lam("extinguisher", () => ({ color: "#d4373b" })));
  // building ends + roof + ground far below
  b2.add(uvFull(wallQuad(BX0, ZC + CORR + 0.12, BX0, ZW, GY, TOP, 1)), tile);
  b2.add(uvFull(wallQuad(BX1, ZW, BX1, ZC + CORR + 0.12, GY, TOP, 1)), tile);
  b2.add(floorQuad(BX0, BX1, ZW - 1.4, ZC + CORR + 0.12, TOP, 2), lam("roof", () => ({ color: "#8d8a84" })));
  b2.add(floorQuad(-420, 420, -420, 420, GY, 6), lam("groundNight", () => ({ color: "#2c2c3a" })));
  b2.build(g, false);
  // the night city all around the building
  h.cities.apt = new City(g, { c: [0, 0], r0: 38, r1: 330, n: 170, y0: GY, hMin: 18, hMax: 120, seed: 23 });
  h.grids.push(h.cities.apt.windows);
  O.push({ min: [BX0, GY, ZW - 1.4], max: [BX1, -0.0001, ZW], what: "lower balconies" });
}

function buildProsInt(g: THREE.Group, h: SetHandles) {
  const X0 = -2.6, X1 = 2.6, Z0 = -2.6, Z1 = 3.0, H = 2.8, ZC = Z1 + 0.12, CZ = ZC + 2.5;
  const DOOR: [number, number, number, number] = [-1.4, -0.4, 0, 2.1];
  const b = new Batch(), O = h.obstacles.prosInt;
  b.add(floorQuad(X0, X1, Z0, Z1, 0, 1), lam("carpet", () => ({ map: P.carpet() })));
  const upper = lam("officeWall", () => ({ map: P.wallpaper("office", "#e9e6dc", "rgba(200,195,180,0.3)") }));
  const lower = lam("panelWood", () => ({ map: P.panelWood() }));
  const wall2 = (x0: number, z0: number, x1: number, z1: number, n: THREE.Vector3, p: THREE.Vector3, hole?: [number, number, number, number]) => {
    const grp = new THREE.Group();
    if (!hole) { grp.add(mesh(wallQuad(x0, z0, x1, z1, 0, 1.0, 1), lower)); grp.add(mesh(wallQuad(x0, z0, x1, z1, 1.0, H, 1.2), upper)); }
    else {
      const z = z0, face: 1 | -1 = n.z > 0 ? 1 : -1, lo = Math.min(x0, x1), hi = Math.max(x0, x1);
      for (const q of holedWallZ(z, lo, hi, 0, 1.0, [hole[0], hole[1], hole[2], Math.min(1.0, hole[3])], face)) grp.add(mesh(q, lower));
      for (const q of holedWallZ(z, lo, hi, 1.0, H, [hole[0], hole[1], Math.max(1.0, hole[2]), hole[3]], face, 1.2)) grp.add(mesh(q, upper));
    }
    g.add(grp); h.walls.prosInt.push({ mesh: grp, p, n });
  };
  wall2(X0, Z1, X0, Z0, V(1, 0, 0), V(X0, 0, 0));
  wall2(X1, Z0, X1, Z1, V(-1, 0, 0), V(X1, 0, 0));
  wall2(X0, Z0, X1, Z0, V(0, 0, 1), V(0, 0, Z0), [-1.6, 1.6, 1.0, 2.5]);
  wall2(X1, Z1, X0, Z1, V(0, 0, -1), V(0, 0, Z1), DOOR);
  addWall(g, h, "prosInt", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceilOff", () => ({ color: "#f2f0ea" })), V(0, -1, 0), V(0, H, 0));
  for (const [x, z] of [[-1.2, -0.6], [1.2, -0.6], [0, 1.6]] as const) { const l = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.04, 0.3), lampMat(2.4)); l.position.set(x, H - 0.03, z); g.add(l); }
  const city = new THREE.Mesh(new THREE.PlaneGeometry(10, 5), unlit("cityD", () => ({ map: P.skyline(false), color: new THREE.Color(1.05, 1.05, 1.05) })));
  city.position.set(0, 1.8, Z0 - 2.5); g.add(city);
  const alu = M.alu();
  for (const [a, c, y0, y1] of [[-1.62, 1.62, 0.96, 1.02], [-1.62, 1.62, 2.48, 2.54], [-1.62, -1.56, 1.0, 2.5], [1.56, 1.62, 1.0, 2.5], [-0.03, 0.03, 1.0, 2.5]] as const)
    b.add(boxGeo(V(a, y0, Z0 - 0.05), V(c, y1, Z0 + 0.04)), alu);
  // bookshelves of binders (left wall), desk + PC + documents, chair, sofa set, flag, plant
  solid(b, h, "prosInt", [X0, 0, -2.2], [X0 + 0.4, 2.2, 0.9], M.woodDark(), "bookshelf");
  b.add(uvFull(wallQuad(X0 + 0.401, 0.9, X0 + 0.401, -2.2, 0.05, 2.15, 1)), lam("binders", () => ({ map: P.binders() })));
  const desk = phong("desk", () => ({ color: "#8a5a34", specular: "#d9b48a", shininess: 30 }));
  solid(b, h, "prosInt", [-0.95, 0.72, -1.15], [0.95, 0.78, -0.25], desk, "desk");
  b.add(boxGeo(V(-0.95, 0, -0.32), V(0.95, 0.72, -0.27)), desk);
  for (const x of [-0.95, 0.9]) b.add(boxGeo(V(x, 0, -1.15), V(x + 0.05, 0.72, -0.27)), desk);
  b.add(boxGeo(V(0.45, 0.78, -1.0), V(0.75, 0.86, -0.72)), M.manila());
  b.add(boxGeo(V(0.47, 0.86, -0.98), V(0.73, 0.92, -0.74)), lam("manila2", () => ({ color: "#d9b25a" })));
  b.add(boxGeo(V(-0.62, 0.78, -0.95), V(-0.46, 0.8, -0.82)), lam("stampPad", () => ({ color: "#b02a2a" })));
  b.add(boxGeo(V(-0.85, 0.78, -1.1), V(-0.45, 0.8, -1.05)), M.black());
  b.add(boxGeo(V(-0.8, 0.8, -1.12), V(-0.5, 1.06, -1.08)), M.black());
  const mon = new THREE.Mesh(new THREE.PlaneGeometry(0.27, 0.2), glowMat("#cfe6ff", 1.1)); mon.position.set(-0.65, 0.93, -1.075); g.add(mon);
  b.add(cylAt(0.25, 0.78, -0.95, 0.04, 0.07, 12), lam("teacup", () => ({ color: "#3a6a5a" })));
  b.add(boxGeo(V(-0.3, 0, -1.85), V(0.3, 0.48, -1.35)), M.black());
  b.add(boxGeo(V(-0.3, 0.48, -1.88), V(0.3, 1.25, -1.8)), M.black());
  const sofa = lam("sofa", () => ({ color: "#5a4a3a" }));
  solid(b, h, "prosInt", [1.45, 0, 0.6], [2.5, 0.42, 1.2], sofa, "sofa"); b.add(boxGeo(V(2.3, 0.42, 0.6), V(2.5, 0.8, 1.2)), sofa);
  solid(b, h, "prosInt", [1.45, 0, 2.0], [2.5, 0.42, 2.6], sofa, "sofa 2");
  solid(b, h, "prosInt", [1.6, 0, 1.3], [2.35, 0.38, 1.9], M.wood(), "coffee table");
  b.add(cylAt(-2.2, 0, -2.35, 0.025, 1.9, 8), M.steel());
  const flagTex = (() => { const c = document.createElement("canvas"); c.width = 300; c.height = 200; const x = c.getContext("2d")!; x.fillStyle = "#fbfbf8"; x.fillRect(0, 0, 300, 200); x.fillStyle = "#c8102e"; x.beginPath(); x.arc(150, 100, 60, 0, Math.PI * 2); x.fill(); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; })();
  const flag = new THREE.Mesh(new THREE.PlaneGeometry(0.6, 0.4), lam("hinomaru", () => ({ map: flagTex, side: THREE.DoubleSide }))); flag.position.set(-1.88, 1.6, -2.35); g.add(flag);
  plant(b, 2.3, 0, -2.3, 1.4);
  // wall pieces: 誠実 scroll, certificates, clock, 11月16日 calendar
  wallSign(g, "seijitsu", 0.42, V(X1 - 0.012, 1.55, -1.5), -Math.PI / 2);
  wallSign(g, "certificate", 0.55, V(X1 - 0.012, 1.7, -0.4), -Math.PI / 2);
  wallSign(g, "certificate", 0.55, V(X1 - 0.012, 1.7, 0.35), -Math.PI / 2);
  clock(g, h, "prosInt", V(0.9, 2.35, Z1 - 0.012), Math.PI, 0.34, 10.2);
  wallSign(g, "cal16", 0.42, V(1.8, 1.55, Z1 - 0.012), Math.PI);
  // the decision document (on the prosecutor's side of the desk, within his reach) + the red stamp imprint + the
  // nameplate + the 3D stamp (held by his 3D arm in world.ts)
  b.build(g);
  const doc = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.4), unlit("docFace", () => ({ map: signTex("document"), color: new THREE.Color(0.97, 0.97, 0.97) })));
  doc.rotation.x = -Math.PI / 2; doc.position.set(0, 0.782, -0.9); doc.userData.sign = true; g.add(doc);
  const mark = new THREE.Mesh(new THREE.PlaneGeometry(0.24, 0.12), new THREE.MeshBasicMaterial({ map: signTex("fukisoStamp"), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4 }));
  mark.rotation.set(-Math.PI / 2, 0, 0.08); mark.position.set(0.0, 0.784, -0.88); mark.layers.set(NOINK); mark.userData.sign = true; g.add(mark);
  const plate = new THREE.Group(), pb = new Batch();
  pb.add(new THREE.BoxGeometry(0.38, 0.12, 0.04), M.woodDark()); pb.build(plate);
  plate.add(signPlane(signTex("kenji"), 0.36, 0.1125, V(0, 0, 0.0205), 0, 1.0));
  plate.position.set(0.55, 0.84, -0.3); plate.rotation.x = -0.25; g.add(plate);
  const stamp = new THREE.Group(), stb = new Batch();
  stb.add(new THREE.CylinderGeometry(0.035, 0.045, 0.16, 16).translate(0, 0.14, 0), lam("stampHandle", () => ({ color: "#6a4a32" })));
  stb.add(new THREE.SphereGeometry(0.05, 16, 12).translate(0, 0.24, 0), lam("stampHandle", () => ({ color: "#6a4a32" })));
  stb.add(new THREE.BoxGeometry(0.25, 0.05, 0.13).translate(0, 0.04, 0), lam("stampBase", () => ({ color: "#c62f2f" })));
  stb.build(stamp); stamp.position.set(0.3, 0.79, -0.98); stamp.rotation.y = 0.08; g.add(stamp);
  h.stamp3d = stamp; h.stampMark = mark;
  // ---- the door (opens IN, posed per shot) and the corridor of 福岡地方検察庁 outside ----
  const c = new Batch();
  reveal(c, lam("revealOff", () => ({ color: "#d9d4c8" })), DOOR, Z1, ZC);
  for (const q of holedWallZ(ZC, -8, 8, 0, H, DOOR, 1, 1.2)) c.add(q, lam("corrOffWall", () => ({ map: P.wallpaper("corr", "#e4e0d4", "rgba(190,185,170,0.3)") })));
  c.add(floorQuad(-8, 8, ZC, CZ, 0, 1.2), lam("lino", () => ({ map: P.lino() })));
  c.add(wallQuad(8, CZ, -8, CZ, 0, H, 1.2), lam("corrOffWall2", () => ({ map: P.wallpaper("corr2", "#dcd8cc", "rgba(190,185,170,0.3)") })));
  c.add(quad(V(-8, H, CZ), V(8, H, CZ), V(8, H, ZC), V(-8, H, ZC)), lam("ceilOff", () => ({ color: "#f2f0ea" })));
  c.add(wallQuad(-8, CZ, -8, ZC, 0, H, 1.2), lam("corrOffWall2", () => ({ color: "#dcd8cc" })));
  c.add(wallQuad(8, ZC, 8, CZ, 0, H, 1.2), lam("corrOffWall2", () => ({ color: "#dcd8cc" })));
  for (const x of [-6, -3, 0, 3, 6]) { const l = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.04, 0.3), lampMat(2.4)); l.position.set(x, H - 0.03, ZC + 1.25); g.add(l); }
  c.add(boxGeo(V(-1.48, 0, ZC), V(-1.4, 2.18, ZC + 0.04)), M.frame()); c.add(boxGeo(V(-0.4, 0, ZC), V(-0.32, 2.18, ZC + 0.04)), M.frame());
  c.add(boxGeo(V(-1.48, 2.1, ZC), V(-0.32, 2.18, ZC + 0.04)), M.frame());
  // neighbouring doors (closed), a bench, a water cooler, a notice board
  for (const x of [-5.5, 3.2]) c.add(uvFull(wallQuad(x, ZC + 0.01, x + 1.0, ZC + 0.01, 0, 2.1, 1)), lam("offDoor", () => ({ color: "#8a6a4a" })));
  solid(c, h, "prosInt", [1.0, 0, CZ - 0.45], [2.6, 0.45, CZ - 0.05], M.woodDark(), "bench");
  solid(c, h, "prosInt", [-3.0, 0, CZ - 0.4], [-2.6, 1.2, CZ - 0.05], lam("cooler", () => ({ color: "#e9ecf0" })), "water cooler");
  c.add(boxGeo(V(-6.5, 1.0, CZ - 0.04), V(-4.5, 2.0, CZ)), lam("cork", () => ({ color: "#b98a5a" })));
  c.build(g);
  wallSign(g, "kenjishitsu", 0.62, V(0.1, 1.75, ZC + 0.012), 0);
  wallSign(g, "kensatsuPlate", 1.3, V(-3.3, 2.15, ZC + 0.012), 0);
  wallSign(g, "career", 0.8, V(3.7, 2.35, ZC + 0.012), 0);
  wallSign(g, "seigi", 0.4, V(5.2, 1.5, CZ - 0.012), Math.PI);
  wallSign(g, "bouhan", 0.45, V(-5.2, 1.5, CZ - 0.012), Math.PI);
  const door = new THREE.Group(), leaf = new THREE.Mesh(new THREE.BoxGeometry(1.0, 2.08, 0.05), lam("offDoorLeaf", () => ({ color: "#8a6a4a" })));
  leaf.position.set(-0.5, 1.04, 0); leaf.castShadow = true; door.add(leaf); door.position.set(-0.4, 0, Z1 + 0.03); g.add(door); h.prosDoor = door;
}

function buildInterro(g: THREE.Group, h: SetHandles) {
  const X0 = -2.3, X1 = 2.3, Z0 = -2.4, Z1 = 2.8, H = 2.6;
  const b = new Batch();
  b.add(floorQuad(X0, X1, Z0, Z1, 0, 1.5), lam("lino", () => ({ map: P.lino() })));
  const bl = lam("blocks", () => ({ map: P.blocks() }));
  const W = (x0: number, z0: number, x1: number, z1: number, n: THREE.Vector3, p: THREE.Vector3, extra: THREE.Object3D[] = []) =>
    addWall(g, h, "interro", wallQuad(x0, z0, x1, z1, 0, H, 1.6), bl, n, p, extra);
  W(X0, Z1, X0, Z0, V(1, 0, 0), V(X0, 0, 0));
  W(X1, Z0, X1, Z1, V(-1, 0, 0), V(X1, 0, 0));
  W(X0, Z0, X1, Z0, V(0, 0, 1), V(0, 0, Z0));
  W(X1, Z1, X0, Z1, V(0, 0, -1), V(0, 0, Z1));
  // the fluorescent tube hangs from the ceiling and is cut away with it (the top-down crane looks down through both)
  const tube = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.06, 0.3), unlit("fluoro", () => ({ color: new THREE.Color(3.2, 3.6, 3.5) }))); tube.position.set(0, H - 0.05, 0);
  addWall(g, h, "interro", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceilInt", () => ({ color: "#c9d2cf" })), V(0, -1, 0), V(0, H, 0), [tube]);
  const frame = M.frame();
  // one-way mirror (back), door + 取調室 plaque (right), 警察署 plaque, clock, calendar (left), blinds + scroll + poster (front)
  b.add(boxGeo(V(-1.35, 0.95, Z0), V(1.35, 2.05, Z0 + 0.05)), frame);
  b.add(wallQuad(-1.25, Z0 + 0.055, 1.25, Z0 + 0.055, 1.02, 1.98, 1), phong("mirror", () => ({ map: P.glassMirror(), color: "#ffffff", specular: "#e6f0ff", shininess: 120 })));
  b.add(boxGeo(V(X1 - 0.06, 0, 0.3), V(X1, 2.1, 1.35)), frame);
  b.add(wallQuad(X1 - 0.065, 0.38, X1 - 0.065, 1.27, 0.04, 2.04, 1), lam("intDoor", () => ({ map: P.steelDoor() })));
  wallSign(g, "torishirabe", 0.8, V(X1 - 0.07, 2.32, 0.82), -Math.PI / 2);
  wallSign(g, "keisatsusho", 1.5, V(X0 + 0.02, 2.1, -0.9), Math.PI / 2);
  clock(g, h, "interro", V(X0 + 0.02, 1.55, 0.6), Math.PI / 2, 0.36, 23.1);
  wallSign(g, "cal1", 0.4, V(X0 + 0.02, 1.4, 1.6), Math.PI / 2, 0.95);
  b.add(boxGeo(V(-1.7, 1.0, Z1 - 0.05), V(-0.3, 2.2, Z1)), frame);
  b.add(wallQuad(-0.35, Z1 - 0.055, -1.65, Z1 - 0.055, 1.05, 2.15, 1), lam("blinds", () => ({ map: P.blinds() })));
  wallSign(g, "seigi", 0.4, V(0.5, 1.6, Z1 - 0.012), Math.PI);
  wallSign(g, "bouhan", 0.4, V(1.4, 1.5, Z1 - 0.012), Math.PI);
  // fluorescent ceiling light, metal table, chairs, filing cabinets, scribe desk + PC, coat rack, desk lamp, papers
  const metal = phong("table", () => ({ color: "#8e98a4", specular: "#e0e6ee", shininess: 50 }));
  solid(b, h, "interro", [-0.75, 0.72, -0.45], [0.75, 0.76, 0.45], metal, "table");
  for (const [x, z] of [[-0.7, -0.4], [0.7, -0.4], [-0.7, 0.4], [0.7, 0.4]] as const) b.add(boxGeo(V(x - 0.025, 0, z - 0.025), V(x + 0.025, 0.72, z + 0.025)), metal);
  for (const x of [-1.0, 1.0]) {
    b.add(boxGeo(V(x - 0.22, 0.44, -0.22), V(x + 0.22, 0.48, 0.22)), frame);
    b.add(boxGeo(V(x + Math.sign(x) * 0.2 - 0.02, 0.48, -0.22), V(x + Math.sign(x) * 0.2 + 0.02, 0.95, 0.22)), frame);
    for (const [dx, dz] of [[-0.2, -0.2], [0.2, -0.2], [-0.2, 0.2], [0.2, 0.2]] as const) b.add(boxGeo(V(x + dx - 0.02, 0, dz - 0.02), V(x + dx + 0.02, 0.44, dz + 0.02)), frame);
  }
  b.add(boxGeo(V(-0.45, 0.76, -0.2), V(-0.1, 0.79, 0.15)), M.manila());
  b.add(boxGeo(V(0.15, 0.76, -0.1), V(0.4, 0.775, 0.2)), M.paper());
  b.add(cylAt(0.0, 0.76, 0.0, 0.07, 0.11, 14), lam("cup", () => ({ color: "#f1ece0" })));
  b.add(cylAt(0.55, 0.76, -0.3, 0.06, 0.02, 14), M.black()); b.add(cylAt(0.55, 0.78, -0.3, 0.012, 0.3, 6), M.steel());
  const dl = new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.1, 14, 1, true), lampMat(2.8)); dl.position.set(0.5, 1.12, -0.25); dl.rotation.z = 0.5; g.add(dl);
  for (const x of [0.9, 1.45]) solid(b, h, "interro", [x, 0, Z1 - 0.55], [x + 0.5, 1.3, Z1 - 0.05], lam("fileCab", () => ({ color: "#7d8792" })), "filing cabinet");
  for (const x of [0.9, 1.45]) for (const y of [0.35, 0.75, 1.1]) b.add(boxGeo(V(x + 0.18, y, Z1 - 0.57), V(x + 0.32, y + 0.03, Z1 - 0.55)), M.steel());
  solid(b, h, "interro", [X0, 0.72, -2.3], [X0 + 0.7, 0.76, -1.3], lam("scribeDesk", () => ({ color: "#9aa3ad" })), "scribe desk");
  b.add(boxGeo(V(X0 + 0.02, 0, -2.25), V(X0 + 0.06, 0.72, -1.35)), metal);
  b.add(boxGeo(V(X0 + 0.15, 0.76, -2.0), V(X0 + 0.2, 1.05, -1.6)), M.black());
  const pc = new THREE.Mesh(new THREE.PlaneGeometry(0.38, 0.26), glowMat("#bfe6d8", 1.0)); pc.position.set(X0 + 0.205, 0.91, -1.8); pc.rotation.y = Math.PI / 2; g.add(pc);
  b.add(cylAt(-1.9, 0, 2.3, 0.03, 1.7, 8), M.frame());
  b.add(boxGeo(V(-2.05, 1.1, 2.2), V(-1.75, 1.65, 2.4)), lam("coat2", () => ({ color: "#3a3f4c" })));
  b.add(cylAt(2.05, 0, -2.1, 0.16, 1.1, 12), lam("waterTank", () => ({ color: "#d9e4ee" })));
  b.build(g);
}

export function buildSets(root: THREE.Object3D): SetHandles {
  const groups = Object.fromEntries(SET_NAMES.map((n) => { const gr = new THREE.Group(); gr.position.set(...ORIGIN[n]); gr.visible = false; root.add(gr); return [n, gr]; })) as Record<SetName, THREE.Group>;
  const h = {
    groups, walls: Object.fromEntries(SET_NAMES.map((n) => [n, [] as Wall[]])) as Record<SetName, Wall[]>,
    obstacles: Object.fromEntries(SET_NAMES.map((n) => [n, [] as Obstacle[]])) as Record<SetName, Obstacle[]>,
    nightOnly: [], dayOnly: [], clocks: [], cities: {}, grids: [],
  } as unknown as SetHandles;
  buildStreet(groups.street, h);
  buildApt(groups.apt, h);
  buildProsInt(groups.prosInt, h);
  buildInterro(groups.interro, h);
  return h;
}
