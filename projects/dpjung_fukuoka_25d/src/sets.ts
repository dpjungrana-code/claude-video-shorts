// The Fukuoka short's painted 3D world: six sets in one scene, each at its own origin and shown only for its shots.
//   street   Fukuoka street (Nakasu-like): asphalt, tiled sidewalks with tactile strips, mid-rise facades (lit windows at
//            night), projecting neon signs, street lamps, utility poles + wires, vending machines, the パトカー.
//   apt      1K apartment: kitchenette with knife block, bed, low table, window onto the night city, calendar, door.
//   stage    the verdict stage: spotlight pool, velvet backdrop, columns, the giant 在留カード, a gavel.
//   prosExt  福岡地方検察庁 entrance (plaque, gate post, 11月16日 board, flag).   prosInt  the prosecutor's office.
//   interro  警察署 interrogation room 取調室: block walls, one-way mirror, metal table, fluorescent light.
// Every material is two-tone (engine shade.ts) except signs and light sources (unlit, FrontSide). Interior walls are
// separate meshes with an inward normal: a wall whose plane the camera is behind is hidden (cutaway set), so a lens is
// never inside or behind a wall. All text is on signPlane()s: never mirrored.
import * as THREE from "three";
import { Batch, V, lam, phong, unlit, boxGeo, boxAt, cylAt, floorQuad, wallQuad, signPlane, quad } from "../../../engines/cartoon_3d_short/src/engine/build";
import { NOINK } from "../../../engines/cartoon_3d_short/src/engine/ink";
import { signTex, signAR, SignName } from "./signs";
import * as P from "./paintjp";

export type SetName = "street" | "apt" | "stage" | "prosExt" | "prosInt" | "interro";
export type V3 = [number, number, number];
export const ORIGIN: Record<SetName, V3> = {
  street: [0, 0, 0], apt: [200, 0, 0], stage: [400, 0, 0], prosExt: [600, 0, 0], prosInt: [700, 0, 0], interro: [800, 0, 0],
};

type Wall = { mesh: THREE.Object3D; p: THREE.Vector3; n: THREE.Vector3 };
export type SetHandles = {
  groups: Record<SetName, THREE.Group>;
  walls: Record<SetName, Wall[]>;
  nightOnly: THREE.Object3D[]; dayOnly: THREE.Object3D[];
  car: THREE.Group; carBar: [THREE.Mesh, THREE.Mesh]; carHalo: [THREE.Sprite, THREE.Sprite];
  aptDoor: THREE.Group;
  gavel: THREE.Group; card: THREE.Group; cardCrack: THREE.Mesh; cardGlow: THREE.Mesh;
  stamp3d: THREE.Group; stampMark: THREE.Mesh;
  halos: THREE.Sprite[];
};

// ---------------- shared materials ----------------
const M = {
  asphalt: () => lam("asphalt", () => ({ map: P.rep(P.asphalt(), 1, 1) })),
  walk: () => lam("walk", () => ({ map: P.sidewalk() })),
  tactile: () => lam("tactile", () => ({ map: P.tactile() })),
  white: () => lam("paintWhite", () => ({ color: "#f2efe6" })),
  curb: () => lam("curb", () => ({ color: "#b9b2a6" })),
  pole: () => phong("pole", () => ({ color: "#4a4f5c", specular: "#777", shininess: 40 })),
  concrete: () => lam("concretePole", () => ({ color: "#b8b4ab" })),
  black: () => phong("carBlack", () => ({ color: "#17191f", specular: "#8a8f99", shininess: 70 })),
  carWhite: () => phong("carWhite", () => ({ color: "#f1f1ee", specular: "#ffffff", shininess: 70 })),
  glass: () => phong("glassDark", () => ({ color: "#26324a", specular: "#c9d6ff", shininess: 90 })),
  tyre: () => lam("tyre", () => ({ color: "#26262c" })),
  wood: () => lam("woodWarm", () => ({ color: "#a8724a" })),
  woodDark: () => lam("woodDark", () => ({ color: "#6e4a30" })),
  steel: () => phong("steel", () => ({ color: "#b9bec8", specular: "#ffffff", shininess: 60 })),
  leaf: (k: number) => { const i = ((k % 3) + 3) % 3; return lam("leaf" + i, () => ({ color: ["#4f9a46", "#5aa64c", "#468c40"][i] })); },
  bark: () => lam("bark", () => ({ color: "#7a5236" })),
};
const lampMat = (k = 3.2) => unlit("lamp" + k, () => ({ color: new THREE.Color(k, k * 0.86, k * 0.62), toneMapped: true }));
const haloMat = (col: string, k = 1.4) => new THREE.SpriteMaterial({ map: P.halo(), color: new THREE.Color(col).multiplyScalar(k), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false });

/** sign on a projecting board: two back-to-back FrontSide planes (readable from both directions, never mirrored) */
const projSign = (g: THREE.Group, b: Batch, name: SignName, x: number, y: number, z: number, w: number, glow: number) => {
  const h = w * signAR(name), tex = signTex(name);
  b.add(boxAt(x, y, z, w + 0.12, h + 0.12, 0.1), M.pole());
  g.add(signPlane(tex, w, h, V(x, y, z + 0.056), 0, glow));
  g.add(signPlane(tex, w, h, V(x, y, z - 0.056), Math.PI, glow));
};
const tree = (b: Batch, x: number, z: number, h: number, k: number) => {
  b.add(cylAt(x, 0, z, 0.12, h * 0.55, 8, 0.09), M.bark());
  for (const [dx, dy, dz, r] of [[0, 0.62, 0, 0.36], [0.22, 0.5, 0.1, 0.27], [-0.2, 0.52, -0.08, 0.28], [0.05, 0.78, -0.05, 0.25]])
    b.add(new THREE.SphereGeometry(r * h, 12, 9).translate(x + dx * h, dy * h, z + dz * h), M.leaf(k));
};

// ---------------- street ----------------
function buildStreet(g: THREE.Group, h: SetHandles) {
  const b = new Batch();
  b.add(floorQuad(-4, 4, -90, 40, 0, 8), M.asphalt());
  for (let z = -88; z < 38; z += 6) b.add(floorQuad(-0.07, 0.07, z, z + 3, 0.006, 1), M.white());       // centre dashes
  for (const s of [-1, 1]) b.add(floorQuad(s > 0 ? 3.75 : -3.85, s > 0 ? 3.85 : -3.75, -90, 40, 0.006, 1), M.white()); // edge lines
  for (let x = -3.6; x < 3.6; x += 0.9) b.add(floorQuad(x, x + 0.45, -17, -13, 0.007, 1), M.white());    // crosswalk
  for (const s of [-1, 1]) {
    const x0 = s > 0 ? 4 : -7, x1 = s > 0 ? 7 : -4;
    b.add(boxGeo(V(x0, 0, -90), V(x1, 0.14, 40), 0), M.walk());
    b.add(floorQuad(x0, x1, -90, 40, 0.141, 2), M.walk());
    b.add(floorQuad(s * 5.1 - 0.15, s * 5.1 + 0.15, -90, 40, 0.143, 0.3), M.tactile());
    b.add(boxGeo(V(s > 0 ? 3.95 : -4.05, 0, -90), V(s > 0 ? 4.05 : -3.95, 0.16, 40)), M.curb());
  }
  // facades: left side faces +x at x = -7, right side faces -x at x = 7
  const walls = ["#d9c7a8", "#c9b8c9", "#b9c4cf", "#e0d2b0", "#c7a38a", "#d4d8c8", "#bfb2a0"];
  const shops = ["#c8282e", "#2a3f8f", "#2f7a4f", "#e8a92a", "#7a2a8c", "#1f6fd0"];
  let k = 0;
  for (const s of [-1, 1]) {
    let z = 32;
    while (z > -86) {
      const w = 7 + ((k * 37) % 6), hgt = 10 + ((k * 53) % 16), d = 10, z0 = z - w, xf = s * 7;
      const key = `b${k}`, wall = walls[k % walls.length];
      const front = lam("jpf" + key, () => ({ map: P.jpFacade(key, w, hgt, wall, 101 + k, shops[k % shops.length]) }));
      const side = lam("jps" + wall, () => ({ color: wall }));
      // body
      b.add(boxGeo(V(s > 0 ? 7 : -7 - d, 0, z0), V(s > 0 ? 7 + d : -7, hgt, z)), side);
      // front facade quad, slightly proud of the body
      const f = s > 0 ? wallQuad(xf - 0.01, z0, xf - 0.01, z, 0, hgt, 1) : wallQuad(xf + 0.01, z, xf + 0.01, z0, 0, hgt, 1);
      f.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
      b.add(f, front);
      // parapet + rooftop box (AC units / water tank silhouettes for the skyline)
      b.add(boxGeo(V(s > 0 ? 7 : -7 - d, hgt, z0), V(s > 0 ? 7 + d : -7, hgt + 0.6, z)), lam("parapet", () => ({ color: "#9a9aa4" })));
      if (k % 3 === 0) b.add(boxAt(s * (7 + d / 2), hgt + 1.2, z0 + w / 2, 2, 1.4, 2), M.concrete());
      // night: lit windows overlay (unlit, HDR, alpha cut) a hair in front of the facade
      const nt = P.jpFacadeNight(key, w, hgt, 101 + k);
      const nm = new THREE.Mesh(new THREE.PlaneGeometry(w, hgt), unlit("jpn" + key, () => ({ map: nt, color: new THREE.Color(2.1, 2.0, 1.8), alphaTest: 0.5 })));
      nm.position.set(xf - s * 0.03, hgt / 2, z0 + w / 2); nm.rotation.y = -s * Math.PI / 2;
      g.add(nm); h.nightOnly.push(nm);
      z -= w + 0.4; k++;
    }
  }
  // end buildings across the street (both directions)
  for (const [zf, dir] of [[-92, 1], [44, -1]] as const) {
    const key = `end${dir}`, w = 30, hgt = 22;
    const front = lam("jpf" + key, () => ({ map: P.jpFacade(key, w, hgt, "#cdb9a5", 7 + dir, "#c8282e") }));
    const q = dir > 0 ? wallQuad(-15, zf, 15, zf, 0, hgt, 1) : wallQuad(15, zf, -15, zf, 0, hgt, 1);
    q.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
    b.add(q, front);
    const nm = new THREE.Mesh(new THREE.PlaneGeometry(w, hgt), unlit("jpn" + key, () => ({ map: P.jpFacadeNight(key, w, hgt, 7 + dir), color: new THREE.Color(2.1, 2.0, 1.8), alphaTest: 0.5 })));
    nm.position.set(0, hgt / 2, zf + dir * 0.03); nm.rotation.y = dir > 0 ? 0 : Math.PI;
    g.add(nm); h.nightOnly.push(nm);
  }
  // projecting neon signs (both faces readable), the NOV 1 billboard (day only)
  projSign(g, b, "ramen", -5.9, 4.0, -6, 2.0, 1.7);
  projSign(g, b, "izakaya", -5.9, 5.2, -19, 2.0, 1.7);
  projSign(g, b, "karaoke", -5.9, 4.4, -33, 2.2, 1.7);
  projSign(g, b, "pharmacy", 5.9, 3.8, -13, 1.9, 1.6);
  projSign(g, b, "nakasu", 5.9, 6.2, -27, 2.4, 1.7);
  projSign(g, b, "ramen", 5.9, 4.2, 14, 1.9, 1.7);
  const bb = new THREE.Group(), b2 = new Batch();
  projSign(bb, b2, "nov1", 5.4, 4.6, -4, 2.6, 1.0);
  b2.add(boxAt(6.4, 4.6 + 1.3 * signAR("nov1") + 0.14, -4, 1.4, 0.12, 0.12), M.pole()); // bracket above the board, never across its face
  b2.build(bb); g.add(bb); h.dayOnly.push(bb);
  // street lamps (night: glowing heads + halos), utility poles + wires, vending machines, planters
  for (const s of [-1, 1]) for (let z = 26 - (s > 0 ? 7 : 0); z > -86; z -= 14) {
    const x = s * 4.45;
    b.add(cylAt(x, 0.14, z, 0.07, 5.6, 10, 0.05), M.pole());
    b.add(boxAt(x - s * 0.55, 5.72, z, 1.2, 0.08, 0.08), M.pole());
    const head = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.08, 0.26), lampMat(3.4)); head.position.set(x - s * 1.05, 5.66, z); g.add(head);
    const hs = new THREE.Sprite(haloMat("#ffd9a0", 0.9)); hs.position.set(x - s * 1.05, 5.55, z); hs.scale.setScalar(2.6); hs.layers.set(NOINK); g.add(hs);
    h.nightOnly.push(hs); h.halos.push(hs);
  }
  const poles: V3[] = [];
  for (const s of [-1, 1]) for (let z = 20; z > -86; z -= 21) { const x = s * 6.75; poles.push([x, 0, z]); b.add(cylAt(x, 0.14, z, 0.16, 9, 12, 0.12), M.concrete()); b.add(boxAt(x, 8.4, z, 1.6, 0.12, 0.12), M.pole()); b.add(cylAt(x + 0.5, 8.1, z, 0.16, 0.5, 10), M.pole()); }
  for (let i = 0; i + 1 < poles.length; i++) {
    const a = poles[i], c = poles[i + 1];
    if (a[0] !== c[0]) continue;
    for (const dx of [-0.7, 0, 0.7]) {
      const p0 = V(a[0] + dx, 8.45, a[2]), p1 = V(c[0] + dx, 8.45, c[2]);
      const pts = Array.from({ length: 9 }, (_, j) => { const u = j / 8; return p0.clone().lerp(p1, u).add(V(0, -0.55 * 4 * u * (1 - u), 0)); });
      b.add(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 16, 0.018, 4), M.black());
    }
  }
  for (const [x, z] of [[-6.55, 3.6], [-6.55, 4.6]] as const) {
    b.add(boxAt(x - 0.05, 0.14 + 0.93, z, 0.8, 1.86, 0.9), lam("vendBody", () => ({ color: "#e9ecf0" })));
    const vm = signPlane(signTex("vending"), 0.78, 1.56, V(x + 0.36, 1.05, z), Math.PI / 2, 1.25);
    g.add(vm);
  }
  for (const [x, z] of [[5.6, 8], [-5.6, -11], [5.6, -22], [-5.6, 12]] as const) {
    b.add(boxAt(x, 0.14 + 0.25, z, 0.9, 0.5, 1.6), lam("planter", () => ({ color: "#8a7a6a" })));
    for (let j = 0; j < 3; j++) b.add(new THREE.SphereGeometry(0.42, 12, 9).translate(x + (j - 1) * 0.08, 0.95, z + (j - 1) * 0.45), M.leaf(j));
  }
  for (const [x, z] of [[-5.5, 20], [5.5, -40], [-5.5, -50]] as const) tree(b, x, z, 4.6, (x * 3) | 0);
  b.build(g);
  // the patrol car パトカー (posed per shot)
  const car = new THREE.Group(), cb = new Batch();
  cb.add(boxGeo(V(-0.86, 0.28, -2.3), V(0.86, 0.62, 2.3)), M.black());
  cb.add(boxGeo(V(-0.87, 0.62, -2.28), V(0.87, 1.02, 2.28)), M.carWhite());
  cb.add(boxGeo(V(-0.86, 0.62, 1.2), V(0.86, 0.95, 2.3)), M.black());                         // black hood (front)
  cb.add(boxGeo(V(-0.76, 1.02, -1.05), V(0.76, 1.46, 0.85)), M.carWhite());                     // cabin
  cb.add(quad(V(-0.77, 1.06, 0.86), V(0.77, 1.06, 0.86), V(0.7, 1.42, 0.6), V(-0.7, 1.42, 0.6)), M.glass());  // windscreen
  cb.add(quad(V(0.77, 1.06, -1.06), V(-0.77, 1.06, -1.06), V(-0.7, 1.42, -0.85), V(0.7, 1.42, -0.85)), M.glass());
  for (const s of [-1, 1]) {
    cb.add(s > 0 ? wallQuad(0.775, 0.8, 0.775, -0.95, 1.08, 1.4, 1) : wallQuad(-0.775, -0.95, -0.775, 0.8, 1.08, 1.4, 1), M.glass());
    for (const z of [-1.45, 1.45]) cb.add(new THREE.CylinderGeometry(0.33, 0.33, 0.24, 18).rotateZ(Math.PI / 2).translate(s * 0.78, 0.33, z), M.tyre());
  }
  cb.add(boxAt(0, 1.47, -0.1, 1.3, 0.04, 0.3), M.pole());
  cb.build(car);
  const barL = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.14, 0.26), unlit("barOn", () => ({ color: new THREE.Color(5, 0.25, 0.25) })));
  const barR = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.14, 0.26), unlit("barOn", () => ({ color: new THREE.Color(5, 0.25, 0.25) })));
  barL.position.set(-0.31, 1.56, -0.1); barR.position.set(0.31, 1.56, -0.1); car.add(barL, barR);
  const hl = new THREE.Sprite(haloMat("#ff2a2a", 1.6)), hr = new THREE.Sprite(haloMat("#ff2a2a", 1.6));
  hl.position.set(-0.4, 1.6, -0.1); hr.position.set(0.4, 1.6, -0.1);
  for (const s of [hl, hr]) { s.scale.setScalar(2.4); s.layers.set(NOINK); car.add(s); }
  for (const s of [-1, 1]) {
    car.add(signPlane(signTex("carDoor"), 1.1, 0.44, V(s * 0.885, 0.82, 0.15), s * Math.PI / 2, 1.0));
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.12, 0.04), unlit("headlamp", () => ({ color: new THREE.Color(4, 3.8, 3.4) }))); lamp.position.set(s * 0.58, 0.8, 2.31); car.add(lamp);
    const tail = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.1, 0.04), unlit("taillamp", () => ({ color: new THREE.Color(3, 0.2, 0.2) }))); tail.position.set(s * 0.6, 0.85, -2.31); car.add(tail);
  }
  car.add(signPlane(signTex("carRear"), 0.8, 0.2, V(0, 0.7, -2.315), Math.PI, 1.0));
  g.add(car);
  h.car = car; h.carBar = [barL, barR]; h.carHalo = [hl, hr];
}

// ---------------- interiors: walls with cutaway ----------------
const addWall = (g: THREE.Group, h: SetHandles, set: SetName, geo: THREE.BufferGeometry, mat: THREE.Material, n: THREE.Vector3, p: THREE.Vector3, extra: THREE.Object3D[] = []) => {
  const grp = new THREE.Group();
  const m = new THREE.Mesh(geo, mat); m.castShadow = false; m.receiveShadow = true; grp.add(m); // walls/ceilings never block the key light (cutaway set)
  for (const e of extra) grp.add(e);
  g.add(grp); h.walls[set].push({ mesh: grp, p, n });
};
const mesh = (geo: THREE.BufferGeometry, mat: THREE.Material) => { const m = new THREE.Mesh(geo, mat); m.castShadow = false; m.receiveShadow = true; return m; };

function buildApt(g: THREE.Group, h: SetHandles) {
  const X0 = -1.7, X1 = 1.7, Z0 = -3.6, Z1 = 3.2, H = 2.45;
  const b = new Batch();
  const wp = lam("aptWall", () => ({ map: P.rep(P.wallpaper("apt", "#efe2c8", "rgba(214,190,150,0.35)"), 1, 1) }));
  const base = lam("baseboard", () => ({ color: "#8a5a3a" }));
  b.add(floorQuad(X0, X1, Z0, 2.3, 0, 2), lam("aptFloor", () => ({ map: P.woodFloor() })));
  b.add(floorQuad(X0, X1, 2.3, Z1, 0.0, 0.5), lam("genkanTile", () => ({ map: P.sidewalk() })));
  b.add(boxGeo(V(X0, 0, 2.28), V(X1, 0.06, 2.34)), base);
  // walls (separate: cutaway)
  addWall(g, h, "apt", wallQuad(X0, Z1, X0, Z0, 0, H, 1.2), wp, V(1, 0, 0), V(X0, 0, 0), [mesh(boxGeo(V(X0, 0, Z0), V(X0 + 0.03, 0.08, Z1)), base)]);
  addWall(g, h, "apt", wallQuad(X1, Z0, X1, Z1, 0, H, 1.2), wp, V(-1, 0, 0), V(X1, 0, 0), [mesh(boxGeo(V(X1 - 0.03, 0, Z0), V(X1, 0.08, Z1)), base)]);
  const back = new THREE.Group();
  for (const [a, c, y0, y1] of [[X0, -0.95, 0, H], [0.95, X1, 0, H], [-0.95, 0.95, 0, 0.8], [-0.95, 0.95, 2.1, H]] as const) back.add(mesh(wallQuad(a, Z0, c, Z0, y0, y1, 1.2), wp));
  g.add(back); h.walls.apt.push({ mesh: back, p: V(0, 0, Z0), n: V(0, 0, 1) });
  const front = new THREE.Group();
  for (const [a, c, y0, y1] of [[X1, 1.45, 0, H], [0.45, X0, 0, H], [1.45, 0.45, 2.05, H]] as const) front.add(mesh(wallQuad(a, Z1, c, Z1, y0, y1, 1.2), wp));
  g.add(front); h.walls.apt.push({ mesh: front, p: V(0, 0, Z1), n: V(0, 0, -1) });
  addWall(g, h, "apt", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceil", () => ({ color: "#f4efe4" })), V(0, -1, 0), V(0, H, 0));
  // window: aluminium frame, sill, curtains, the night city beyond
  const alu = phong("alu", () => ({ color: "#c9cdd4", specular: "#ffffff", shininess: 50 }));
  for (const [a, c, y0, y1] of [[-0.97, 0.97, 0.78, 0.84], [-0.97, 0.97, 2.08, 2.14], [-0.97, -0.91, 0.78, 2.14], [0.91, 0.97, 0.78, 2.14], [-0.03, 0.03, 0.78, 2.14]] as const)
    b.add(boxGeo(V(a, y0, Z0 - 0.06), V(c, y1, Z0 + 0.04)), alu);
  b.add(boxGeo(V(-1.0, 0.74, Z0), V(1.0, 0.8, Z0 + 0.14)), lam("sill", () => ({ color: "#efe7d8" })));
  const city = new THREE.Mesh(new THREE.PlaneGeometry(9, 4.5), unlit("cityN", () => ({ map: P.skyline(true), color: new THREE.Color(1.15, 1.15, 1.15) })));
  city.position.set(0, 1.6, Z0 - 2.2); g.add(city);
  const cur = lam("curtain", () => ({ map: P.curtain("apt", "#3a6fb0"), side: THREE.DoubleSide }));
  for (const s of [-1, 1]) b.add(wallQuad(s < 0 ? -1.45 : 0.85, Z0 + 0.12, s < 0 ? -0.85 : 1.45, Z0 + 0.12, 0.55, 2.3, 0.6), cur);
  b.add(cylAt(0, 2.3, Z0 + 0.12, 0.02, 0.02, 6).rotateZ(Math.PI / 2), alu);
  // ceiling lamp
  const lamp = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.06, 24), lampMat(2.6)); lamp.position.set(0, H - 0.04, -0.6); g.add(lamp);
  // kitchenette on the left wall by the entrance: fridge, counter (cabinet doors), sink, hob, knife block, wall cupboards
  const cab = lam("cabinet", () => ({ map: P.cabinet() }));
  b.add(boxGeo(V(X0, 0, 0.0), V(X0 + 0.62, 1.35, 0.62)), phong("fridge", () => ({ color: "#eef0f2", specular: "#ffffff", shininess: 40 })));
  b.add(boxAt(X0 + 0.64, 0.95, 0.5, 0.03, 0.5, 0.04), M.steel());
  b.add(boxGeo(V(X0, 0, 0.68), V(X0 + 0.6, 0.86, 2.26)), lam("counterBody", () => ({ color: "#efe7d8" })));
  const cf = wallQuad(X0 + 0.601, 2.26, X0 + 0.601, 0.68, 0.06, 0.82, 1); cf.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
  b.add(cf, cab);
  b.add(boxGeo(V(X0, 0.86, 0.66), V(X0 + 0.64, 0.9, 2.28)), M.steel());
  b.add(boxGeo(V(X0 + 0.1, 0.84, 0.9), V(X0 + 0.5, 0.905, 1.35)), lam("sinkIn", () => ({ color: "#6f7680" })));
  b.add(cylAt(X0 + 0.12, 0.9, 1.12, 0.02, 0.3, 8), M.steel());
  for (const z of [1.65, 1.98]) b.add(cylAt(X0 + 0.32, 0.9, z, 0.12, 0.012, 18), M.black());
  b.add(boxGeo(V(X0 + 0.38, 0.9, 2.02), V(X0 + 0.52, 1.12, 2.14)), M.woodDark());           // knife block
  for (const dz of [0.025, 0.06, 0.095]) b.add(cylAt(X0 + 0.45, 1.12, 2.02 + dz, 0.014, 0.11, 6), M.black());
  b.add(boxGeo(V(X0, 1.55, 0.68), V(X0 + 0.34, 2.25, 2.26)), lam("wallCab", () => ({ color: "#e7dcc6" })));
  const uf = wallQuad(X0 + 0.341, 2.26, X0 + 0.341, 0.68, 1.55, 2.25, 1); uf.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
  b.add(uf, cab);
  // bed (right wall), low table + cushions + mugs, shelf, poster, calendar, coat hook
  b.add(boxGeo(V(0.62, 0, Z0 + 0.05), V(X1, 0.3, -1.45)), M.woodDark());
  b.add(boxGeo(V(0.66, 0.3, Z0 + 0.08), V(X1 - 0.02, 0.46, -1.5)), lam("mattress", () => ({ color: "#f3efe6" })));
  b.add(boxGeo(V(0.64, 0.46, -2.9), V(X1, 0.53, -1.45)), lam("blanket", () => ({ map: P.blanket() })));
  b.add(boxGeo(V(0.8, 0.46, Z0 + 0.12), V(1.55, 0.6, Z0 + 0.5)), lam("pillow", () => ({ color: "#ffffff" })));
  b.add(boxGeo(V(-0.55, 0.3, -1.75), V(0.45, 0.36, -0.95)), M.wood());
  for (const [x, z] of [[-0.5, -1.7], [0.4, -1.7], [-0.5, -1.0], [0.4, -1.0]] as const) b.add(boxGeo(V(x - 0.03, 0, z - 0.03), V(x + 0.03, 0.3, z + 0.03)), M.wood());
  for (const [x, z, c] of [[-0.2, -1.4, "#d4373b"], [0.15, -1.25, "#f1ece0"]] as const) b.add(cylAt(x, 0.36, z, 0.045, 0.1, 12), lam("mug" + c, () => ({ color: c })));
  for (const [x, z] of [[-0.05, -2.15], [-0.05, -0.55]] as const) b.add(boxGeo(V(x - 0.25, 0, z - 0.25), V(x + 0.25, 0.08, z + 0.25)), lam("cushion", () => ({ color: "#5a8f5a" })));
  b.add(boxGeo(V(X0, 1.3, -3.2), V(X0 + 0.3, 1.34, -2.3)), M.wood());
  for (let i = 0; i < 7; i++) b.add(boxGeo(V(X0 + 0.04, 1.34, -3.15 + i * 0.12), V(X0 + 0.24, 1.58 - (i % 3) * 0.04, -3.06 + i * 0.12)), lam("book" + (i % 4), () => ({ color: ["#2f5f9a", "#c8473f", "#e8c46a", "#2f7a4f"][i % 4] })));
  const poster = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 0.68), lam("himalaya", () => ({ map: P.himalaya() }))); poster.position.set(X0 + 0.012, 1.62, -1.6); poster.rotation.y = Math.PI / 2; g.add(poster);
  g.add(signPlane(signTex("calendar"), 0.42, 0.52, V(X1 - 0.012, 1.6, 0.1), -Math.PI / 2, 0.95));
  b.add(boxAt(0.0, 1.7, Z1 - 0.06, 0.5, 0.05, 0.06), M.woodDark());
  b.build(g);
  // the entrance door (posed per shot: 0 closed .. 1 open) and the corridor beyond it
  const door = new THREE.Group(), leaf = new THREE.Mesh(new THREE.BoxGeometry(0.98, 2.03, 0.05), lam("steelDoor", () => ({ map: P.steelDoor() })));
  leaf.position.set(-0.49, 1.015, 0); leaf.castShadow = true; door.add(leaf); door.position.set(1.44, 0, Z1); g.add(door); h.aptDoor = door;
  const corridor = new THREE.Mesh(new THREE.PlaneGeometry(4, 3), lam("corridor", () => ({ map: P.blocks() }))); corridor.position.set(1, 1.5, Z1 + 1.6); corridor.rotation.y = Math.PI; g.add(corridor);
  const clamp = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 0.04, 16), lampMat(2.2)); clamp.position.set(1, 2.5, Z1 + 1.2); g.add(clamp);
}

function buildStage(g: THREE.Group, h: SetHandles) {
  const b = new Batch();
  b.add(floorQuad(-16, 16, -16, 16, 0, 2), lam("stageGround", () => ({ color: "#241a2c" })));
  const top = new THREE.CylinderGeometry(4.4, 4.5, 0.28, 48);
  b.add(top.translate(0, 0.14, 0), lam("stageFloor", () => ({ map: P.stageFloor() })));
  const curtain = new THREE.CylinderGeometry(8, 8, 10, 64, 1, true, 0.3 * Math.PI, 1.4 * Math.PI).translate(0, 5, 0);
  const vel = P.velvet(); vel.repeat.set(5, 1);
  b.add(curtain, lam("velvet", () => ({ map: vel, side: THREE.BackSide })));
  const stone = lam("stoneClad", () => ({ map: P.stoneClad() }));
  for (const x of [-3.4, 3.4]) {
    b.add(cylAt(x, 0.28, -3.2, 0.38, 5.4, 20, 0.34), stone);
    b.add(boxAt(x, 5.9, -3.2, 1.0, 0.4, 1.0), stone); b.add(boxAt(x, 0.45, -3.2, 1.0, 0.34, 1.0), stone);
  }
  // easel + the giant residence card (unlit face: always readable), crack overlay, red danger glow
  for (const s of [-1, 1]) b.add(boxGeo(V(s * 0.6 - 0.04, 0.28, -1.75), V(s * 0.6 + 0.04, 2.0, -1.68)), M.woodDark());
  b.add(boxGeo(V(-0.95, 0.78, -1.72), V(0.95, 0.86, -1.5)), M.woodDark());
  // gavel table + sound block
  b.add(boxGeo(V(1.25, 0.28, 0.3), V(2.15, 1.05, 1.0)), M.woodDark());
  b.add(cylAt(1.7, 1.05, 0.65, 0.2, 0.08, 24), M.wood());
  b.build(g);
  const card = new THREE.Group();
  const slab = mesh(new THREE.BoxGeometry(1.86, 1.18, 0.04), lam("cardEdge", () => ({ color: "#e9eef6" })));
  card.add(slab);
  card.add(signPlane(signTex("zairyu"), 1.8, 1.125, V(0, 0, 0.0215), 0, 1.0));
  const crackTex = (() => { const c = document.createElement("canvas"); c.width = 1024; c.height = 640; const g2 = c.getContext("2d")!;
    g2.strokeStyle = "#5a0d12"; g2.lineCap = "round";
    const seg = (x: number, y: number, a: number, len: number, w: number, d: number) => { if (d > 4 || w < 1) return; const x2 = x + Math.cos(a) * len, y2 = y + Math.sin(a) * len; g2.lineWidth = w; g2.beginPath(); g2.moveTo(x, y); g2.lineTo(x2, y2); g2.stroke(); seg(x2, y2, a + 0.5 * Math.sin(d * 7.1 + x), len * 0.8, w * 0.75, d + 1); if (d % 2 === 0) seg(x2, y2, a - 0.9, len * 0.55, w * 0.6, d + 2); };
    for (const a of [0.2, 1.3, 2.4, 3.6, 4.7, 5.6]) seg(520, 300, a, 140, 12, 0);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; })();
  const crack = new THREE.Mesh(new THREE.PlaneGeometry(1.8, 1.125), new THREE.MeshBasicMaterial({ map: crackTex, transparent: true, depthWrite: false }));
  crack.position.z = 0.024; crack.layers.set(NOINK); card.add(crack);
  const glow = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 1.8), new THREE.MeshBasicMaterial({ map: P.lightPool(), color: new THREE.Color(3, 0.2, 0.25), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  glow.position.z = -0.05; glow.layers.set(NOINK); card.add(glow);
  card.position.set(0, 1.45, -1.62); card.rotation.x = -0.12; g.add(card);
  h.card = card; h.cardCrack = crack; h.cardGlow = glow;
  // spot cone + floor pool (additive, never inked)
  const cone = new THREE.Mesh(new THREE.ConeGeometry(3.4, 11, 48, 1, true), new THREE.MeshBasicMaterial({ color: new THREE.Color(0.07, 0.06, 0.045), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.FrontSide, fog: false }));
  cone.position.set(0, 5.5, 0); cone.layers.set(NOINK); g.add(cone);
  const pool = new THREE.Mesh(new THREE.CircleGeometry(3.6, 48).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: P.lightPool(), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, color: new THREE.Color(0.7, 0.62, 0.5) }));
  pool.position.set(0, 0.29, 0.3); pool.layers.set(NOINK); g.add(pool);
  const spot = new THREE.Mesh(new THREE.CircleGeometry(0.5, 32), lampMat(4)); spot.position.set(0, 11, 0); spot.rotation.x = Math.PI / 2; g.add(spot);
  // gavel: pivots at the handle end on the block (posed per shot: 0 raised .. 1 struck)
  const gavel = new THREE.Group(), gb = new Batch();
  gb.add(new THREE.CylinderGeometry(0.03, 0.03, 0.5, 10).rotateZ(Math.PI / 2).translate(-0.25, 0, 0), M.woodDark());
  gb.add(new THREE.CylinderGeometry(0.085, 0.085, 0.3, 18).translate(-0.5, 0, 0), M.wood());
  for (const y of [-0.13, 0.13]) gb.add(new THREE.CylinderGeometry(0.092, 0.092, 0.03, 18).translate(-0.5, y, 0), lam("gavelBand", () => ({ color: "#c9a54a" })));
  gb.build(gavel);
  gavel.position.set(2.15, 1.2, 0.65); g.add(gavel); h.gavel = gavel;
}

function buildProsExt(g: THREE.Group, h: SetHandles) {
  const b = new Batch();
  const tiles = P.stoneClad();
  b.add(floorQuad(-30, 30, -6, 30, 0, 3), lam("plaza", () => ({ map: tiles })));
  const w = 26, hgt = 16;
  const front = lam("prosFac", () => ({ map: P.jpFacade("pros", w, hgt, "#d9cfbd", 33, "#5c5547") }));
  b.add(boxGeo(V(-13, 0, -18), V(13, hgt, -6)), lam("prosSide", () => ({ color: "#cfc3ae" })));
  const fq = wallQuad(-13, -5.99, 13, -5.99, 0, hgt, 1); fq.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
  b.add(fq, front);
  // entrance canopy on pillars, glass doors, steps
  const stone = lam("stoneClad", () => ({ map: P.stoneClad() }));
  b.add(boxGeo(V(-3.6, 3.3, -6), V(3.6, 3.9, -3.2)), stone);
  for (const x of [-3.2, 3.2]) b.add(boxGeo(V(x - 0.25, 0, -3.6), V(x + 0.25, 3.3, -3.1)), stone);
  b.add(wallQuad(-2.4, -5.95, 2.4, -5.95, 0.3, 3.2, 1), phong("glassDoor", () => ({ color: "#3a4c66", specular: "#dfe8ff", shininess: 80 })));
  for (const x of [-1.2, 0, 1.2]) b.add(boxGeo(V(x - 0.04, 0.3, -5.96), V(x + 0.04, 3.2, -5.9)), M.steel());
  for (let i = 0; i < 3; i++) b.add(boxGeo(V(-4 - i * 0.2, 0, -6 + i * 0.4 + 0.4), V(4 + i * 0.2, 0.3 - i * 0.1, -6 + i * 0.4 + 0.8)), stone);
  g.add(signPlane(signTex("kensatsu"), 6.2, 6.2 * signAR("kensatsu"), V(0, 3.6, -3.18), 0, 1.0));
  // gate post with its own plaque, the 11月16日 board, flag pole (hinomaru), trees, neighbours
  b.add(boxGeo(V(4.2, 0, 1.6), V(5.2, 2.0, 2.2)), stone);
  g.add(signPlane(signTex("kensatsu"), 0.95, 0.95 * signAR("kensatsu"), V(4.7, 1.55, 2.215), 0, 1.0));
  for (const s of [-1, 1]) b.add(boxGeo(V(-2.6 + s * 0.42 - 0.03, 0, 2.15), V(-2.6 + s * 0.42 + 0.03, 1.05, 2.2)), M.woodDark());
  g.add(signPlane(signTex("nov16"), 1.15, 1.15 * signAR("nov16"), V(-2.6, 1.32, 2.23), 0, 1.0));
  b.add(boxGeo(V(-2.6 - 0.6, 0.98, 2.18), V(-2.6 + 0.6, 1.72, 2.215)), M.woodDark());
  b.add(cylAt(-7, 0, -2, 0.07, 10, 10, 0.05), M.steel());
  const flagTex = (() => { const c = document.createElement("canvas"); c.width = 300; c.height = 200; const x = c.getContext("2d")!; x.fillStyle = "#fbfbf8"; x.fillRect(0, 0, 300, 200); x.fillStyle = "#c8102e"; x.beginPath(); x.arc(150, 100, 60, 0, Math.PI * 2); x.fill(); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; })();
  const flag = new THREE.Mesh(new THREE.PlaneGeometry(1.8, 1.2), lam("hinomaru", () => ({ map: flagTex, side: THREE.DoubleSide }))); flag.position.set(-6.1, 9.2, -2); g.add(flag);
  for (const [x, z] of [[-9, 3], [8.5, 3.5], [-11, -2], [11, -1.5]] as const) tree(b, x, z, 5, (x | 0) & 3);
  for (const [x0, x1, hh] of [[-40, -14, 20], [14, 40, 24]] as const) {
    const key = `pn${x0}`;
    b.add(boxGeo(V(x0, 0, -26), V(x1, hh, -8)), lam("pnSide" + x0, () => ({ color: "#c8ccd4" })));
    const q = wallQuad(x0, -7.99, x1, -7.99, 0, hh, 1); q.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
    b.add(q, lam("jpf" + key, () => ({ map: P.jpFacade(key, x1 - x0, hh, "#c3cad6", 51 + x0, "#2a3f8f") })));
  }
  b.build(g);
}

function buildProsInt(g: THREE.Group, h: SetHandles) {
  const X0 = -2.6, X1 = 2.6, Z0 = -2.6, Z1 = 3.0, H = 2.8;
  const b = new Batch();
  b.add(floorQuad(X0, X1, Z0, Z1, 0, 1), lam("carpet", () => ({ map: P.carpet() })));
  const upper = lam("officeWall", () => ({ map: P.wallpaper("office", "#e9e6dc", "rgba(200,195,180,0.3)") }));
  const lower = lam("panelWood", () => ({ map: P.panelWood() }));
  const wall2 = (x0: number, z0: number, x1: number, z1: number, n: THREE.Vector3, p: THREE.Vector3, holes?: [number, number, number, number]) => {
    const grp = new THREE.Group();
    grp.add(mesh(wallQuad(x0, z0, x1, z1, 0, 1.0, 1), lower));
    if (!holes) grp.add(mesh(wallQuad(x0, z0, x1, z1, 1.0, H, 1.2), upper));
    else {
      const [a, c, y0, y1] = holes, L = (u: number) => [x0 + (x1 - x0) * u, z0 + (z1 - z0) * u] as const;
      const len = Math.hypot(x1 - x0, z1 - z0), ua = a / len, uc = c / len;
      const [ax, az] = L(ua), [cx, cz] = L(uc);
      grp.add(mesh(wallQuad(x0, z0, ax, az, 1.0, H, 1.2), upper), mesh(wallQuad(cx, cz, x1, z1, 1.0, H, 1.2), upper));
      grp.add(mesh(wallQuad(ax, az, cx, cz, 1.0, y0, 1.2), upper), mesh(wallQuad(ax, az, cx, cz, y1, H, 1.2), upper));
    }
    g.add(grp); h.walls.prosInt.push({ mesh: grp, p, n });
  };
  wall2(X0, Z1, X0, Z0, V(1, 0, 0), V(X0, 0, 0));
  wall2(X1, Z0, X1, Z1, V(-1, 0, 0), V(X1, 0, 0));
  wall2(X0, Z0, X1, Z0, V(0, 0, 1), V(0, 0, Z0), [1.0, 4.2, 1.0, 2.5]);
  wall2(X1, Z1, X0, Z1, V(0, 0, -1), V(0, 0, Z1));
  addWall(g, h, "prosInt", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceilOff", () => ({ color: "#f2f0ea" })), V(0, -1, 0), V(0, H, 0));
  const city = new THREE.Mesh(new THREE.PlaneGeometry(10, 5), unlit("cityD", () => ({ map: P.skyline(false), color: new THREE.Color(1.05, 1.05, 1.05) })));
  city.position.set(0, 1.8, Z0 - 2.5); g.add(city);
  const alu = phong("alu", () => ({ color: "#c9cdd4", specular: "#ffffff", shininess: 50 }));
  for (const [a, c, y0, y1] of [[-1.62, 1.62, 0.96, 1.02], [-1.62, 1.62, 2.48, 2.54], [-1.62, -1.56, 1.0, 2.5], [1.56, 1.62, 1.0, 2.5], [-0.03, 0.03, 1.0, 2.5]] as const)
    b.add(boxGeo(V(a, y0, Z0 - 0.05), V(c, y1, Z0 + 0.04)), alu);
  // bookshelves of binders (left wall), desk with the decision document, stamp pad, files, nameplate, chair
  const shelves = lam("binders", () => ({ map: P.binders() }));
  b.add(boxGeo(V(X0, 0, -2.2), V(X0 + 0.4, 2.2, 1.4)), M.woodDark());
  const sf = wallQuad(X0 + 0.401, 1.4, X0 + 0.401, -2.2, 0.05, 2.15, 1); sf.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
  b.add(sf, shelves);
  const desk = phong("desk", () => ({ color: "#8a5a34", specular: "#d9b48a", shininess: 30 }));
  b.add(boxGeo(V(-0.95, 0.72, -1.15), V(0.95, 0.78, -0.25)), desk);
  b.add(boxGeo(V(-0.95, 0, -0.32), V(0.95, 0.72, -0.27)), desk);
  for (const x of [-0.95, 0.9]) b.add(boxGeo(V(x, 0, -1.15), V(x + 0.05, 0.72, -0.27)), desk);
  b.add(boxGeo(V(0.45, 0.78, -1.0), V(0.75, 0.86, -0.72)), lam("manila", () => ({ color: "#e9c46a" })));
  b.add(boxGeo(V(0.47, 0.86, -0.98), V(0.73, 0.92, -0.74)), lam("manila2", () => ({ color: "#d9b25a" })));
  b.add(boxGeo(V(-0.62, 0.78, -0.95), V(-0.46, 0.8, -0.82)), lam("stampPad", () => ({ color: "#b02a2a" })));
  b.add(boxGeo(V(-0.3, 0, -1.85), V(0.3, 0.48, -1.35)), M.black());
  b.add(boxGeo(V(-0.3, 0.48, -1.88), V(0.3, 1.25, -1.8)), M.black());
  b.build(g);
  const doc = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.4), unlit("docFace", () => ({ map: signTex("document"), color: new THREE.Color(0.97, 0.97, 0.97) })));
  doc.rotation.x = -Math.PI / 2; doc.position.set(0, 0.782, -0.62); doc.userData.sign = true; g.add(doc);
  const mark = new THREE.Mesh(new THREE.PlaneGeometry(0.24, 0.12), new THREE.MeshBasicMaterial({ map: signTex("fukisoStamp"), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4 }));
  mark.rotation.set(-Math.PI / 2, 0, 0.08); mark.position.set(0.0, 0.784, -0.6); mark.layers.set(NOINK); mark.userData.sign = true; g.add(mark);
  const plate = new THREE.Group(), pb = new Batch();
  pb.add(new THREE.BoxGeometry(0.38, 0.12, 0.04), M.woodDark()); pb.build(plate);
  plate.add(signPlane(signTex("kenji"), 0.36, 0.1125, V(0, 0, 0.0205), 0, 1.0));
  plate.position.set(0.55, 0.84, -0.3); plate.rotation.x = -0.25; g.add(plate);
  // the 3D stamp used for the 不起訴 insert (posed per shot)
  const stamp = new THREE.Group(), stb = new Batch();
  stb.add(new THREE.CylinderGeometry(0.035, 0.045, 0.16, 16).translate(0, 0.14, 0), lam("stampHandle", () => ({ color: "#6a4a32" })));
  stb.add(new THREE.SphereGeometry(0.05, 16, 12).translate(0, 0.24, 0), lam("stampHandle", () => ({ color: "#6a4a32" })));
  stb.add(new THREE.BoxGeometry(0.25, 0.05, 0.13).translate(0, 0.04, 0), lam("stampBase", () => ({ color: "#c62f2f" })));
  stb.build(stamp); stamp.position.set(0, 0.79, -0.6); stamp.rotation.y = 0.08; g.add(stamp);
  h.stamp3d = stamp; h.stampMark = mark;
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
  addWall(g, h, "interro", quad(V(X0, H, Z0), V(X1, H, Z0), V(X1, H, Z1), V(X0, H, Z1)), lam("ceilInt", () => ({ color: "#c9d2cf" })), V(0, -1, 0), V(0, H, 0));
  // one-way mirror (back), door + 取調室 plaque (right), 警察署 plaque + clock (left)
  const frame = phong("frameDark", () => ({ color: "#2a2f3a", specular: "#888", shininess: 40 }));
  b.add(boxGeo(V(-1.35, 0.95, Z0), V(1.35, 2.05, Z0 + 0.05)), frame);
  b.add(wallQuad(-1.25, Z0 + 0.055, 1.25, Z0 + 0.055, 1.02, 1.98, 1), phong("mirror", () => ({ map: P.glassMirror(), color: "#ffffff", specular: "#e6f0ff", shininess: 120 })));
  b.add(boxGeo(V(X1 - 0.06, 0, 0.3), V(X1, 2.1, 1.35)), frame);
  b.add(wallQuad(X1 - 0.065, 0.38, X1 - 0.065, 1.27, 0.04, 2.04, 1), lam("intDoor", () => ({ map: P.steelDoor() })));
  g.add(signPlane(signTex("torishirabe"), 0.8, 0.8 * signAR("torishirabe"), V(X1 - 0.07, 2.32, 0.82), -Math.PI / 2, 1.0));
  g.add(signPlane(signTex("keisatsusho"), 1.5, 1.5 * signAR("keisatsusho"), V(X0 + 0.02, 2.05, -0.7), Math.PI / 2, 1.0));
  b.add(cylAt(X0 + 0.02, 1.55, 1.1, 0.2, 0.04, 24).rotateZ(Math.PI / 2).translate(0, 0, 0), lam("clockFace", () => ({ color: "#f4f1ea" })));
  // fluorescent ceiling light, metal table, chairs, file + notebook on the table
  const tube = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.06, 0.3), unlit("fluoro", () => ({ color: new THREE.Color(3.2, 3.6, 3.5) }))); tube.position.set(0, H - 0.05, 0); g.add(tube);
  const metal = phong("table", () => ({ color: "#8e98a4", specular: "#e0e6ee", shininess: 50 }));
  b.add(boxGeo(V(-0.75, 0.72, -0.45), V(0.75, 0.76, 0.45)), metal);
  for (const [x, z] of [[-0.7, -0.4], [0.7, -0.4], [-0.7, 0.4], [0.7, 0.4]] as const) b.add(boxGeo(V(x - 0.025, 0, z - 0.025), V(x + 0.025, 0.72, z + 0.025)), metal);
  for (const x of [-1.0, 1.0]) {
    b.add(boxGeo(V(x - 0.22, 0.44, -0.22), V(x + 0.22, 0.48, 0.22)), frame);
    for (const [dx, dz] of [[-0.2, -0.2], [0.2, -0.2], [-0.2, 0.2], [0.2, 0.2]] as const) b.add(boxGeo(V(x + dx - 0.02, 0, dz - 0.02), V(x + dx + 0.02, 0.44, dz + 0.02)), frame);
  }
  b.add(boxGeo(V(-0.45, 0.76, -0.2), V(-0.1, 0.79, 0.15)), lam("manila", () => ({ color: "#e9c46a" })));
  b.add(boxGeo(V(0.15, 0.76, -0.1), V(0.4, 0.775, 0.2)), lam("note", () => ({ color: "#f4efe2" })));
  b.add(cylAt(0.0, 0.76, 0.0, 0.07, 0.11, 14), lam("cup", () => ({ color: "#f1ece0" })));
  b.build(g);
}

export function buildSets(root: THREE.Object3D): SetHandles {
  const names: SetName[] = ["street", "apt", "stage", "prosExt", "prosInt", "interro"];
  const groups = Object.fromEntries(names.map((n) => { const gr = new THREE.Group(); gr.position.set(...ORIGIN[n]); gr.visible = false; root.add(gr); return [n, gr]; })) as Record<SetName, THREE.Group>;
  const h = { groups, walls: Object.fromEntries(names.map((n) => [n, [] as Wall[]])) as Record<SetName, Wall[]>, nightOnly: [], dayOnly: [], halos: [] } as unknown as SetHandles;
  buildStreet(groups.street, h);
  buildApt(groups.apt, h);
  buildStage(groups.stage, h);
  buildProsExt(groups.prosExt, h);
  buildProsInt(groups.prosInt, h);
  buildInterro(groups.interro, h);
  return h;
}
