// A real 3D arm for a card character (Stage.links): sleeve upper arm + forearm (3D two-bone IK, elbow down / out),
// shirt cuff and a closed fist around a 3D prop's handle (the prosecutor's 不起訴 stamp). It starts exactly at the
// card's shoulder joint (rig.ts RigOut, mapped through the card's billboard yaw), so from any camera angle the hand
// grips the prop and the prop never floats. Two-tone world materials + the world ink pass: same look as the sets.
import * as THREE from "three";
import { lam } from "./build";
import { SU } from "./cast";

const CYL = new THREE.CylinderGeometry(1, 1, 1, 16).translate(0, 0.5, 0);
const BALL = new THREE.SphereGeometry(1, 18, 14);
const Y = new THREE.Vector3(0, 1, 0);

export class Arm3D {
  group = new THREE.Group();
  private upper: THREE.Mesh; private fore: THREE.Mesh; private elbow: THREE.Mesh; private cuff: THREE.Mesh; private fist: THREE.Mesh; private thumb: THREE.Mesh;
  private v = new THREE.Vector3(); private q = new THREE.Quaternion();
  constructor(parent: THREE.Object3D) {
    const m = new THREE.MeshLambertMaterial();
    this.upper = new THREE.Mesh(CYL, m); this.fore = new THREE.Mesh(CYL, m); this.elbow = new THREE.Mesh(BALL, m);
    this.cuff = new THREE.Mesh(CYL, m); this.fist = new THREE.Mesh(BALL, m); this.thumb = new THREE.Mesh(BALL, m);
    for (const o of [this.upper, this.fore, this.elbow, this.cuff, this.fist, this.thumb]) { o.castShadow = true; o.receiveShadow = true; this.group.add(o); }
    this.group.visible = false;
    parent.add(this.group);
  }
  private seg(o: THREE.Mesh, a: THREE.Vector3, b: THREE.Vector3, r: number) {
    this.v.subVectors(b, a); const l = this.v.length();
    o.position.copy(a); o.quaternion.copy(this.q.setFromUnitVectors(Y, this.v.normalize())); o.scale.set(r, l, r);
  }
  /** S = shoulder, H = hand (world), side = the card's right axis (world, unit), k = metres per design unit */
  set(S: THREE.Vector3, H: THREE.Vector3, side: THREE.Vector3, k: number, sleeve: string, cuff: string, skin: string) {
    const la = 100 * k, lf = 92 * k;
    const d = new THREE.Vector3().subVectors(H, S);
    let L = d.length();
    const maxL = (la + lf) * 0.995;
    if (L > maxL) { H = S.clone().addScaledVector(d, maxL / L); L = maxL; }
    const dir = d.clone().normalize(), a = (la * la - lf * lf + L * L) / (2 * L), r = Math.sqrt(Math.max(0, la * la - a * a));
    const pole = new THREE.Vector3(0, -1, 0).addScaledVector(side, 0.45);
    const n = pole.sub(dir.clone().multiplyScalar(pole.dot(dir))).normalize();
    const E = S.clone().addScaledVector(dir, a).addScaledVector(n, r);
    const W = H.clone().addScaledVector(new THREE.Vector3().subVectors(H, E).normalize(), -0.03);
    this.seg(this.upper, S, E, 15 * k); this.seg(this.fore, E, W, 13.5 * k);
    this.elbow.position.copy(E); this.elbow.scale.setScalar(14 * k);
    const cuffEnd = W.clone().addScaledVector(new THREE.Vector3().subVectors(H, E).normalize(), 0.018);
    this.seg(this.cuff, W, cuffEnd, 14.5 * k);
    this.fist.position.copy(H); this.fist.scale.set(19 * k, 16 * k, 19 * k);
    this.thumb.position.copy(H).addScaledVector(side, -14 * k).add(new THREE.Vector3(0, 6 * k, 0)); this.thumb.scale.setScalar(7.5 * k);
    const sm = lam("arm|" + sleeve, () => ({ color: sleeve })), cm = lam("arm|" + cuff, () => ({ color: cuff })), hm = lam("arm|" + skin, () => ({ color: skin }));
    this.upper.material = sm; this.fore.material = sm; this.elbow.material = sm; this.cuff.material = cm; this.fist.material = hm; this.thumb.material = hm;
    this.group.visible = true;
  }
  hide() { this.group.visible = false; }
}
/** metres per design unit of a card at scale s */
export const unitM = (s: number) => SU * s;
