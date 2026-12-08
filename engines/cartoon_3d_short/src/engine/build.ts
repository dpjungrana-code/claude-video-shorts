// Static scenery helpers (from upstream templates/bridge/build.ts, mromidev/claude-animated-shorts, MIT): merged
// batches (one mesh per material), two-tone Lambert materials, quads / boxes / cylinders. The town, Kenney kit and
// chain strands of the bridge short are not needed here and were left out.
// Added: `unlit()` for painted signs and glowing sources, and `signPlane()`: a FrontSide plane whose canvas text can
// never be seen mirrored (from behind it is invisible), which is how every Japanese sign in our sets is built.
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { twoTone } from "./shade";

export const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

// ---------------- materials (shared, cached) ----------------
const mats = new Map<string, THREE.Material>();
/** two-tone Lambert (shade.ts), cached by key */
export const lam = (key: string, make: () => THREE.MeshLambertMaterialParameters) => {
  let m = mats.get(key) as THREE.MeshLambertMaterial | undefined;
  if (!m) { m = twoTone(new THREE.MeshLambertMaterial(make())); mats.set(key, m); }
  return m;
};
/** two-tone Phong with one soft highlight (metal, glass, car paint), cached by key */
export const phong = (key: string, make: () => THREE.MeshPhongMaterialParameters) => {
  let m = mats.get(key) as THREE.MeshPhongMaterial | undefined;
  if (!m) { m = twoTone(new THREE.MeshPhongMaterial(make()), 0.15); mats.set(key, m); }
  return m;
};
/** unlit (painted signs readable in any light; HDR colours > 1 bloom = lamps, neon, lit windows), cached by key */
export const unlit = (key: string, make: () => THREE.MeshBasicMaterialParameters) => {
  let m = mats.get(key) as THREE.MeshBasicMaterial | undefined;
  if (!m) { m = new THREE.MeshBasicMaterial({ side: THREE.FrontSide, ...make() }); mats.set(key, m); }
  return m;
};

// ---------------- geometry pieces ----------------
const f32 = (a: THREE.BufferAttribute | THREE.InterleavedBufferAttribute) => {
  const out = new Float32Array(a.count * a.itemSize);
  for (let i = 0; i < a.count; i++) for (let k = 0; k < a.itemSize; k++) out[i * a.itemSize + k] = a.getComponent(i, k);
  return new THREE.Float32BufferAttribute(out, a.itemSize);
};
/** quad a,b,c,d counter-clockwise seen from its front; uv (u0,v0) at a, (u1,v1) at c */
export const quad = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3, d: THREE.Vector3, u1 = 1, v1 = 1, u0 = 0, v0 = 0) => {
  const g = new THREE.BufferGeometry();
  const n = new THREE.Vector3().subVectors(b, a).cross(new THREE.Vector3().subVectors(d, a)).normalize();
  g.setAttribute("position", new THREE.Float32BufferAttribute([a, b, c, a, c, d].flatMap((v) => [v.x, v.y, v.z]), 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute([0, 1, 2, 3, 4, 5].flatMap(() => [n.x, n.y, n.z]), 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute([u0, v0, u1, v0, u1, v1, u0, v0, u1, v1, u0, v1], 2));
  return g;
};
export const tri = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3) => {
  const g = new THREE.BufferGeometry();
  const n = new THREE.Vector3().subVectors(b, a).cross(new THREE.Vector3().subVectors(c, a)).normalize();
  g.setAttribute("position", new THREE.Float32BufferAttribute([a, b, c].flatMap((v) => [v.x, v.y, v.z]), 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute([0, 1, 2].flatMap(() => [n.x, n.y, n.z]), 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 0.5, 1], 2));
  return g;
};
/** axis box from min to max, texture tiled every `tile` metres (0 = one image per face) */
export const boxGeo = (min: THREE.Vector3, max: THREE.Vector3, tile = 0, bottom = false) => {
  const [x0, y0, z0] = [min.x, min.y, min.z], [x1, y1, z1] = [max.x, max.y, max.z];
  const t = (a: number) => (tile ? a / tile : 1);
  const w = x1 - x0, h = y1 - y0, d = z1 - z0;
  const faces = [
    quad(V(x0, y0, z1), V(x1, y0, z1), V(x1, y1, z1), V(x0, y1, z1), t(w), t(h)),
    quad(V(x1, y0, z0), V(x0, y0, z0), V(x0, y1, z0), V(x1, y1, z0), t(w), t(h)),
    quad(V(x0, y0, z0), V(x0, y0, z1), V(x0, y1, z1), V(x0, y1, z0), t(d), t(h)),
    quad(V(x1, y0, z1), V(x1, y0, z0), V(x1, y1, z0), V(x1, y1, z1), t(d), t(h)),
    quad(V(x0, y1, z1), V(x1, y1, z1), V(x1, y1, z0), V(x0, y1, z0), t(w), t(d)),
  ];
  if (bottom) faces.push(quad(V(x0, y0, z0), V(x1, y0, z0), V(x1, y0, z1), V(x0, y0, z1), t(w), t(d)));
  return mergeGeometries(faces, false);
};
/** box given by centre and size (convenience for props) */
export const boxAt = (cx: number, cy: number, cz: number, sx: number, sy: number, sz: number, tile = 0) =>
  boxGeo(V(cx - sx / 2, cy - sy / 2, cz - sz / 2), V(cx + sx / 2, cy + sy / 2, cz + sz / 2), tile, true);
/** upright cylinder with its base at (x, y, z) */
export const cylAt = (x: number, y: number, z: number, r: number, h: number, seg = 16, rTop = r) =>
  new THREE.CylinderGeometry(rTop, r, h, seg).translate(x, y + h / 2, z);
/** horizontal quad facing up at height y over x0..x1, z0..z1, uv tiled every `tile` m */
export const floorQuad = (x0: number, x1: number, z0: number, z1: number, y = 0, tile = 1) =>
  quad(V(x0, y, z1), V(x1, y, z1), V(x1, y, z0), V(x0, y, z0), (x1 - x0) / tile, (z1 - z0) / tile);
/** vertical wall quad from (x0, z0) to (x1, z1), y0..y1, front = left of the direction a->b seen from above
 *  (i.e. walk from a to b with the wall on your right: you face its front). uv tiled every `tile` m */
export const wallQuad = (x0: number, z0: number, x1: number, z1: number, y0: number, y1: number, tile = 1) => {
  const len = Math.hypot(x1 - x0, z1 - z0);
  return quad(V(x0, y0, z0), V(x1, y0, z1), V(x1, y1, z1), V(x0, y1, z0), len / tile, (y1 - y0) / tile);
};

/** collects pieces by material and merges them into one static mesh per material */
export class Batch {
  private g = new Map<THREE.Material, THREE.BufferGeometry[]>();
  add(geo: THREE.BufferGeometry, mat: THREE.Material, m?: THREE.Matrix4) {
    const src = geo.index ? geo.toNonIndexed() : geo;
    const x = new THREE.BufferGeometry();
    x.setAttribute("position", f32(src.attributes.position));
    if (src.attributes.normal) x.setAttribute("normal", f32(src.attributes.normal)); else x.computeVertexNormals();
    x.setAttribute("uv", src.attributes.uv ? f32(src.attributes.uv) : new THREE.Float32BufferAttribute(new Float32Array(src.attributes.position.count * 2), 2));
    if (m) x.applyMatrix4(m);
    const l = this.g.get(mat);
    if (l) l.push(x); else this.g.set(mat, [x]);
    return this;
  }
  build(parent: THREE.Object3D, cast = true) {
    const out: THREE.Mesh[] = [];
    for (const [mat, list] of this.g) {
      const mesh = new THREE.Mesh(mergeGeometries(list, false), mat);
      mesh.castShadow = cast && !(mat as THREE.MeshBasicMaterial).isMeshBasicMaterial; mesh.receiveShadow = true; mesh.matrixAutoUpdate = false;
      parent.add(mesh); out.push(mesh);
    }
    this.g.clear();
    return out;
  }
}

/** A sign: an unlit FrontSide plane of w x h metres carrying a canvas texture, centred at `pos`, facing direction
 *  `yaw` (0 = faces +z). FrontSide + no negative scale = the text can only ever be seen the right way round. */
export const signPlane = (tex: THREE.Texture, w: number, h: number, pos: THREE.Vector3, yaw: number, glow = 1, key?: string) => {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
    unlit(key ?? `sign_${tex.uuid}_${glow}`, () => ({ map: tex, color: new THREE.Color(glow, glow, glow), transparent: false, alphaTest: 0.5, toneMapped: true })));
  m.position.copy(pos); m.rotation.set(0, yaw, 0);
  m.userData.sign = true;
  return m;
};
