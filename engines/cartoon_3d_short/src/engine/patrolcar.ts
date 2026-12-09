// The Japanese patrol car パトカー (Toyota Crown style, white over black), replacing the boxy one: a sculpted sedan
// built from extruded, bevelled SIDE PROFILES (curved bonnet, raked windscreen, arched roofline, fastback C-pillar,
// short boot), black lower body / white upper body, glass greenhouse with white pillars, silver-rimmed wheels in
// arches, the roof V-shaped red LED light bar 赤色灯 with an alternating red / blue glow, headlamps and tail lamps.
// The 福岡県警 / POLICE text is passed in as sign textures and mounted with signPlane() (never mirrored).
// Local axes: length along +z (front = +z), width x, up y; the origin is the ground centre of the car.
import * as THREE from "three";
import { Batch, V, lam, phong, unlit, signPlane } from "./build";
import { NOINK } from "./ink";

type P = [number, number];
/** side profile (u = along the car, v = up) extruded across the width w, rounded by a bevel; centred on x */
const sideExtrude = (outline: (s: THREE.Shape) => void, w: number, bevel = 0.05) => {
  const s = new THREE.Shape(); outline(s);
  const g = new THREE.ExtrudeGeometry(s, { depth: Math.max(0.01, w - 2 * bevel), bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel * 0.8, bevelSegments: 3, curveSegments: 14 });
  g.rotateY(-Math.PI / 2); // shape x (length) -> +z, extrusion z -> -x
  g.translate((w - 2 * bevel) / 2, 0, 0);
  return g;
};
const poly = (s: THREE.Shape, pts: P[]) => { s.moveTo(pts[0][0], pts[0][1]); for (const p of pts.slice(1)) s.lineTo(p[0], p[1]); s.closePath(); };

export type PatrolCar = { group: THREE.Group; update: (f: number, on: boolean, night: boolean) => void; halfLength: number; halfWidth: number };

export const buildPatrolCar = (signs: { door: THREE.Texture; rear: THREE.Texture }): PatrolCar => {
  const car = new THREE.Group(), b = new Batch();
  const black = phong("pcBlack", () => ({ color: "#121419", specular: "#9aa3b5", shininess: 90 }));
  const white = phong("pcWhite", () => ({ color: "#f3f3f0", specular: "#ffffff", shininess: 80 }));
  const glass = phong("pcGlass", () => ({ color: "#1c2638", specular: "#d8e4ff", shininess: 120 }));
  const tyre = lam("pcTyre", () => ({ color: "#1f1f24" }));
  const rim = phong("pcRim", () => ({ color: "#c9ced8", specular: "#ffffff", shininess: 80 }));
  const W = 1.8, BELT = 0.78;
  // lower body (black): bumpers rounded, wheel arches cut out of the sill line
  b.add(sideExtrude((s) => {
    s.moveTo(-2.42, 0.3);
    s.lineTo(-1.88, 0.3); s.absarc(-1.45, 0.33, 0.43, Math.PI, 0, true);
    s.lineTo(1.02, 0.3); s.absarc(1.45, 0.33, 0.43, Math.PI, 0, true);
    s.lineTo(2.38, 0.3);
    s.quadraticCurveTo(2.52, 0.34, 2.5, 0.52);
    s.quadraticCurveTo(2.48, 0.72, 2.36, BELT);
    s.lineTo(-2.36, BELT + 0.02);
    s.quadraticCurveTo(-2.5, 0.7, -2.48, 0.5);
    s.quadraticCurveTo(-2.48, 0.34, -2.42, 0.3);
  }, W, 0.06), black);
  // upper body (white): bonnet curve, windscreen, arched roof, fastback, short boot
  b.add(sideExtrude((s) => {
    s.moveTo(2.36, BELT);
    s.quadraticCurveTo(2.42, 0.86, 2.3, 0.9);
    s.quadraticCurveTo(1.7, 0.97, 0.98, 1.0);
    s.quadraticCurveTo(0.6, 1.22, 0.3, 1.4);
    s.quadraticCurveTo(-0.3, 1.5, -0.95, 1.41);
    s.quadraticCurveTo(-1.45, 1.2, -1.78, 1.02);
    s.quadraticCurveTo(-2.25, 1.0, -2.38, 0.94);
    s.quadraticCurveTo(-2.42, 0.86, -2.36, BELT + 0.02);
    s.lineTo(2.36, BELT);
  }, W - 0.02, 0.07), white);
  // side glass (slightly proud of the body sides) with A / C pillars left white
  b.add(sideExtrude((s) => {
    s.moveTo(0.86, 1.02); s.quadraticCurveTo(0.55, 1.2, 0.26, 1.35); s.quadraticCurveTo(-0.3, 1.43, -0.86, 1.36);
    s.quadraticCurveTo(-1.25, 1.2, -1.55, 1.03); s.lineTo(0.86, 1.02);
  }, W + 0.01, 0.0), glass);
  // windscreen + rear window: a narrower glass body whose sloped faces sit just outside the white ones
  b.add(sideExtrude((s) => {
    s.moveTo(1.0, 0.99); s.quadraticCurveTo(0.62, 1.225, 0.31, 1.412); s.lineTo(-0.94, 1.42);
    s.quadraticCurveTo(-1.46, 1.205, -1.8, 1.01); s.lineTo(1.0, 0.99);
  }, W - 0.3, 0.0), glass);
  // B pillar (white), door seams, mirrors, grille, bumper lips
  for (const sx of [-1, 1]) {
    b.add(new THREE.BoxGeometry(0.02, 0.36, 0.1).translate(sx * (W / 2 + 0.012), 1.2, -0.28), white);
    for (const z of [0.82, -0.3, -1.42]) b.add(new THREE.BoxGeometry(0.012, 0.6, 0.012).translate(sx * (W / 2 + 0.008), 0.72, z), black);
    b.add(new THREE.BoxGeometry(0.16, 0.1, 0.18).translate(sx * (W / 2 + 0.08), 1.06, 0.78), black);
  }
  b.add(new THREE.BoxGeometry(1.05, 0.2, 0.04).translate(0, 0.6, 2.5), lam("pcGrille", () => ({ color: "#26282e" })));
  b.add(new THREE.BoxGeometry(1.5, 0.06, 0.08).translate(0, 0.36, 2.48), rim);
  // wheels: tyre + silver rim + dark hub
  for (const sx of [-1, 1]) for (const z of [-1.45, 1.45]) {
    b.add(new THREE.CylinderGeometry(0.34, 0.34, 0.24, 22).rotateZ(Math.PI / 2).translate(sx * 0.78, 0.34, z), tyre);
    b.add(new THREE.CylinderGeometry(0.2, 0.2, 0.02, 18).rotateZ(Math.PI / 2).translate(sx * 0.905, 0.34, z), rim);
    b.add(new THREE.CylinderGeometry(0.06, 0.06, 0.03, 10).rotateZ(Math.PI / 2).translate(sx * 0.92, 0.34, z), black);
  }
  // light bar base on the roof
  b.add(new THREE.BoxGeometry(1.3, 0.05, 0.36).translate(0, 1.47, -0.3), black);
  b.build(car);
  for (const m of car.children) m.castShadow = true;
  // V-shaped 赤色灯: two red LED wings swept back from a centre point, plus glow halos
  const ledMat = (k: number, col: THREE.Color) => unlit(`pcLed${k}_${col.getHexString()}`, () => ({ color: col.clone().multiplyScalar(k) }));
  const RED = new THREE.Color(1, 0.06, 0.05), BLUE = new THREE.Color(0.15, 0.3, 1);
  const bars: THREE.Mesh[] = [];
  for (const sx of [-1, 1]) {
    const bar = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.13, 0.2), ledMat(5, RED));
    bar.position.set(sx * 0.3, 1.56, -0.36); bar.rotation.y = sx * 0.22; bar.userData.on = bar.material; car.add(bar); bars.push(bar);
  }
  const off = ledMat(0.35, RED);
  const halo = (col: THREE.Color) => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d")!, gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, "rgba(255,255,255,1)"); gr.addColorStop(0.25, "rgba(255,255,255,0.5)"); gr.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), color: col.clone().multiplyScalar(1.7), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false }));
    sp.scale.setScalar(2.6); sp.layers.set(NOINK); car.add(sp); return sp;
  };
  const halos = [halo(RED), halo(RED), halo(BLUE)];
  halos[0].position.set(-0.42, 1.62, -0.3); halos[1].position.set(0.42, 1.62, -0.3); halos[2].position.set(0, 1.66, -0.3);
  // lamps
  for (const sx of [-1, 1]) {
    const hl = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.1, 0.06), unlit("pcHead", () => ({ color: new THREE.Color(4, 3.8, 3.4) })));
    hl.position.set(sx * 0.62, 0.74, 2.44); hl.rotation.y = -sx * 0.25; car.add(hl);
    const tl = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.09, 0.05), unlit("pcTail", () => ({ color: new THREE.Color(3, 0.15, 0.15) })));
    tl.position.set(sx * 0.6, 0.86, -2.42); car.add(tl);
  }
  // 福岡県警 on both front doors, POLICE on the boot (FrontSide planes facing out)
  for (const sx of [-1, 1]) car.add(signPlane(signs.door, 1.05, 0.42, V(sx * (W / 2 + 0.03), 0.6, 0.25), sx * Math.PI / 2, 1.0));
  car.add(signPlane(signs.rear, 0.74, 0.18, V(0, 0.62, -2.51), Math.PI, 1.0));
  const update = (f: number, on: boolean, night: boolean) => {
    // the bar sweeps left-right in 4-frame phases, a blue accent flashes between the red ones
    const ph = Math.floor(f / 4) % 4;
    bars.forEach((m, i) => { m.material = on && (ph === i * 2 || ph === i * 2 + 1 || !night) ? m.userData.on : off; });
    halos[0].visible = on && night && ph < 2; halos[1].visible = on && night && ph >= 2; halos[2].visible = on && night && ph % 2 === 1;
  };
  return { group: car, update, halfLength: 2.52, halfWidth: W / 2 + 0.1 };
};
