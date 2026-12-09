// The Fukuoka world (structure of upstream templates/bridge/world.ts, mromidev/claude-animated-shorts, MIT): one
// scene holding the four sets (built ONCE per browser tab); update(id, f) poses everything for shot `id` at frame f as a pure function of (id, f),
// so any frame renders identically in any order (Remotion renders frames in parallel and out of order).
//   camera     the scene's continuous rig (camera.ts spline + drift) + 7-frame impact kicks
//   light      camera-relative key light frozen per shot (az/el of the light preset), two-tone uniforms, shadow fit
//   sky / fog  untone()d on-screen targets per light
//   sets       only the shot's set is visible; interior walls the lens is behind are hidden (cutaway); day / night
//              dressing, instanced window grids + skyline beacons, the commuter crowd, the パトカー and its light bar,
//              wall clocks (ticking second hands), doors, the knife, the 在留カード, the stamp
//   cast + fx  pooled canvas cards (articulated CharacterRig characters, rig.ts), squash-and-stretch, blobs, fx, and real
//              3D arms (Stage.links) from a card's shoulder joint to a 3D prop (the stamp in the prosecutor's hand)
//   shadows    the key light's shadow camera is fitted to the whole visible view (camera frustum slice in light space,
//              texel-snapped), so night streets and rooms are shadowed to the horizon, not cut off near the focus
import * as THREE from "three";
import { TONE, CHAR, untone } from "../../../engines/cartoon_3d_short/src/engine/shade";
import { LIGHTS, LOOK } from "../../../engines/cartoon_3d_short/src/engine/lights";
import { NOINK } from "../../../engines/cartoon_3d_short/src/engine/ink";
import { Pool, Actor, Fx, Stage, CamInfo, FPS, SU } from "../../../engines/cartoon_3d_short/src/engine/cast";
import { Arm3D } from "../../../engines/cartoon_3d_short/src/engine/arm3d";
import { Timeline } from "../../../engines/cartoon_3d_short/src/engine/timeline";
import type { Posed, WorldLike } from "../../../engines/cartoon_3d_short/src/engine/Short";
import { buildSets, SetHandles, SetName, ORIGIN, V3 } from "./sets";
import { ShotDef, makeCtx, Cam } from "./shots";
import { shotDef } from "./jsonscene";

const KICK = [1, -0.8, 0.6, -0.45, 0.3, -0.18, 0.08];

export class FukuokaWorld implements WorldLike {
  root = new THREE.Group();
  private tl: Timeline;
  private sets: SetHandles;
  private pool = new Pool();
  private actors: Actor[] = [];
  private fxs: Fx[] = [];
  private arms: Arm3D[] = [];
  private hemi = new THREE.HemisphereLight("#cfe6ff", "#6c5c8c", 1.1);
  private sun = new THREE.DirectionalLight("#fff0d6", 2.6);
  private sky: THREE.Mesh; private skyMat: THREE.ShaderMaterial;
  private fog = new THREE.Fog("#2a2a62", 18, 140);
  private sunCache = new Map<number, THREE.Vector3>();
  private crowdNight = new THREE.Color(0.5, 0.5, 0.72); private crowdDay = new THREE.Color(0.96, 0.96, 0.96);
  private frustum = new THREE.Frustum(); private m4 = new THREE.Matrix4(); private sph = new THREE.Sphere(); private v = new THREE.Vector3();

  constructor(tl: Timeline) {
    this.tl = tl;
    const R = this.root;
    this.skyMat = new THREE.ShaderMaterial({
      uniforms: { c0: { value: new THREE.Color() }, c1: { value: new THREE.Color() }, c2: { value: new THREE.Color() },
        c3: { value: new THREE.Color() }, c4: { value: new THREE.Color() }, e: { value: new THREE.Vector4() } },
      vertexShader: "varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: `uniform vec3 c0, c1, c2, c3, c4; uniform vec4 e; varying vec3 vP;
        void main(){ float el = asin(clamp(normalize(vP).y, -1.0, 1.0));
          vec3 c = mix(c0, c1, smoothstep(0.0, e.x, el));
          c = mix(c, c2, smoothstep(e.x, e.y, el));
          c = mix(c, c3, smoothstep(e.y, e.z, el));
          c = mix(c, c4, smoothstep(e.z, e.w, el));
          gl_FragColor = vec4(c, 1.0); }`,
      side: THREE.BackSide, depthWrite: false, fog: false,
    });
    this.sky = new THREE.Mesh(new THREE.SphereGeometry(1100, 48, 24), this.skyMat);
    this.sky.renderOrder = -1; this.sky.frustumCulled = false; this.sky.layers.set(NOINK);
    R.add(this.sky);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(4096, 4096);
    R.add(this.hemi, this.sun, this.sun.target);
    this.sets = buildSets(R);
  }

  private def(id: number): ShotDef {
    const s = this.tl.shots[id], d = s && shotDef(this.tl, s.key);
    if (!d) throw new Error(`shot ${id}: unknown key ${s?.key}`);
    return d;
  }
  /** shot def by id (scripts/check-shots.ts) */
  shotDef(id: number) { return this.def(id); }
  /** the sets (scripts/check-shots.ts reads the obstacles) */
  get handles() { return this.sets; }
  /** camera of shot id at frame f, set-local, kicks included */
  camAt(id: number, f: number): Cam {
    const d = this.def(id), c = makeCtx(this.tl, id, f), cam = d.cam(c);
    let roll = cam.roll, dy = 0;
    for (const kt of d.kicks?.(c) ?? []) {
      const k = f - Math.round(kt * FPS);
      if (k >= 0 && k < KICK.length) { roll += 0.012 * KICK[k]; dy += 0.018 * KICK[k]; }
    }
    return { ...cam, pos: [cam.pos[0], cam.pos[1] + dy, cam.pos[2]], roll };
  }
  /** key light direction frozen per shot: the shot's mean view direction turned az toward screen right, lifted el */
  private shotSun(id: number, d: ShotDef) {
    let v = this.sunCache.get(id);
    if (v) return v;
    const s = this.tl.shots[id], L = LIGHTS[d.light];
    let fx = 0, fz = 0;
    for (let f = s.a; f < Math.max(s.a + 1, s.b); f += 3) {
      const c = this.camAt(id, f), x = c.look[0] - c.pos[0], z = c.look[2] - c.pos[2], n = Math.hypot(x, z) || 1;
      fx += x / n; fz += z / n;
    }
    const n = Math.hypot(fx, fz) || 1; fx /= n; fz /= n;
    const az = THREE.MathUtils.degToRad(L.az), el = THREE.MathUtils.degToRad(L.el);
    const hx = fx * Math.cos(az) - fz * Math.sin(az), hz = fz * Math.cos(az) + fx * Math.sin(az);
    v = new THREE.Vector3(hx * Math.cos(el), Math.sin(el), hz * Math.cos(el)).normalize();
    this.sunCache.set(id, v);
    return v;
  }
  /** fit the key light's orthographic shadow camera around the visible slice [0, far] m of the view frustum (in
   *  light space, square, radius stepped and centre snapped to whole texels so the shadows never swim) */
  private fitShadow(cam: THREE.PerspectiveCamera, focus: THREE.Vector3, sunDir: THREE.Vector3, far: number, minR: number) {
    const sc = this.sun.shadow.camera;
    this.sun.position.copy(focus).addScaledVector(sunDir, 260); this.sun.target.position.copy(focus);
    sc.position.copy(this.sun.position); sc.lookAt(focus); sc.updateMatrixWorld(); sc.matrixWorldInverse.copy(sc.matrixWorld).invert();
    const fwd = new THREE.Vector3(), up = new THREE.Vector3(), rt = new THREE.Vector3();
    cam.matrixWorld.extractBasis(rt, up, fwd); fwd.negate();
    const th = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const dd of [0.1, far * 0.35, far]) for (const sy of [-1, 1]) for (const sx of [-1, 1]) {
      const p = cam.position.clone().addScaledVector(fwd, dd).addScaledVector(up, sy * dd * th).addScaledVector(rt, sx * dd * th * cam.aspect);
      p.y = Math.max(-1, Math.min(p.y, 30)); // nothing to shadow far below the ground / high in the sky
      p.applyMatrix4(sc.matrixWorldInverse);
      x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x); y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
    }
    const R = Math.max(minR, Math.ceil((Math.max(x1 - x0, y1 - y0) / 2 + 1.5) / 2) * 2), tex = (2 * R) / this.sun.shadow.mapSize.x;
    const cx = Math.round((x0 + x1) / 2 / tex) * tex, cy = Math.round((y0 + y1) / 2 / tex) * tex;
    sc.left = cx - R; sc.right = cx + R; sc.bottom = cy - R; sc.top = cy + R; sc.near = 20; sc.far = 560; sc.updateProjectionMatrix();
    return R;
  }
  private actor(i: number) { while (this.actors.length <= i) this.actors.push(new Actor(this.root)); return this.actors[i]; }
  private fx(i: number) { while (this.fxs.length <= i) this.fxs.push(new Fx(this.root)); return this.fxs[i]; }

  update(id: number, f: number, cam: THREE.PerspectiveCamera, scene: THREE.Scene): Posed {
    const d = this.def(id), c = makeCtx(this.tl, id, f), L = LIGHTS[d.light], K = LOOK[d.light];
    const O = new THREE.Vector3(...ORIGIN[d.set]);
    // ---- camera ----
    const cc = this.camAt(id, f);
    cam.position.set(cc.pos[0] + O.x, cc.pos[1] + O.y, cc.pos[2] + O.z); cam.up.set(0, 1, 0);
    cam.lookAt(cc.look[0] + O.x, cc.look[1] + O.y, cc.look[2] + O.z); cam.rotateZ(cc.roll);
    cam.fov = cc.fov; cam.near = 0.05; cam.far = 1500; cam.updateProjectionMatrix(); cam.updateMatrixWorld();
    cam.layers.enable(NOINK);
    const focus = new THREE.Vector3(cc.look[0], cc.look[1], cc.look[2]).add(O), dist = cam.position.distanceTo(focus);
    const camLocal = cam.position.clone().sub(O);
    // ---- light rig ----
    const sunDir = this.shotSun(id, d);
    this.hemi.color.set(L.sky); this.hemi.groundColor.set(L.ground); this.hemi.intensity = L.hemiI;
    this.sun.color.set(L.sunCol); this.sun.intensity = L.sunI;
    const indoor = d.set === "apt" || d.set === "prosInt" || d.set === "interro";
    const Rr = this.fitShadow(cam, focus, sunDir, indoor ? 14 : 75, indoor ? 4 : 12);
    this.sun.shadow.bias = L.bias; this.sun.shadow.normalBias = L.normalBias * Math.min(3, Rr / 12);
    TONE.uLitCol.value.set(...L.lit); TONE.uShadeCol.value.set(...L.shade); TONE.uShadeLift.value.set(...L.lift);
    TONE.uLambert.value = L.lambert; TONE.uSideK.value = L.sideK; TONE.uTerm.value = L.term; TONE.uBounce.value.set(...K.bounce); TONE.uSat.value = K.sat;
    CHAR.uCharTint.value.set(...L.charTint); CHAR.uCharShade.value = L.charShade; CHAR.uGrad.value = L.charGrad;
    CHAR.uBodyGrad.value = L.bodyGrad; CHAR.uSideTint.value.set(...L.sideTint);
    // ---- sky + fog ----
    const su = this.skyMat.uniforms;
    K.sky.c.forEach((h, i) => untone(h, su["c" + i].value));
    const e = K.sky.e.map((deg) => THREE.MathUtils.degToRad(deg));
    su.e.value.set(e[1], e[2], e[3], e[4]);
    this.sky.position.copy(cam.position);
    untone(L.fog, this.fog.color); this.fog.near = d.fog?.[0] ?? L.fogNear; this.fog.far = d.fog?.[1] ?? L.fogFar;
    scene.fog = this.fog; scene.background = null;
    // ---- sets: visibility, cutaway walls, day/night dressing ----
    const S = this.sets;
    for (const [n, g] of Object.entries(S.groups) as [SetName, THREE.Group][]) g.visible = n === d.set;
    for (const w of S.walls[d.set]) w.mesh.visible = this.v.copy(camLocal).sub(w.p).dot(w.n) > 0.02;
    const night = d.light === "night";
    for (const o of S.nightOnly) o.visible = night;
    for (const o of S.dayOnly) o.visible = !night;
    // lit windows: every light but the daylight ones (the apartment is always at night outside)
    const lit = d.light !== "day" && d.light !== "golden" && d.light !== "office";
    for (const gr of S.grids) gr.setNight(lit);
    S.cities[d.set]?.update(c.t, lit);
    // ---- props ----
    const P = d.props?.(c) ?? {};
    const car = S.car.group;
    car.visible = d.set === "street" && !!P.car;
    if (P.car) { car.position.set(P.car.x, 0, P.car.z); car.rotation.y = P.car.yaw ?? 0; }
    S.car.update(f, !!P.car?.on, night);
    S.aptDoor.rotation.y = 1.7 * (P.door ?? 0);
    S.prosDoor.rotation.y = -1.55 * (P.prosDoor ?? 0);
    const kl = P.knife ?? 0;
    S.knife3d.visible = kl < 0.98; S.knife3d.position.y = 1.12 + 0.55 * kl * kl;
    S.card3d.visible = P.card !== false;
    S.stamp3d.visible = P.stamp !== null && P.stamp !== undefined;
    S.stamp3d.position.set(P.stampX ?? 0.3, 0.79 + (P.stamp ?? 0), P.stampZ ?? -0.98);
    S.stampMark.visible = (P.mark ?? 0) > 0;
    // wall clocks: the second hand ticks once a second, minute / hour hands sweep (time of day h0 + story time)
    for (const k of S.clocks) {
      if (k.set !== d.set) continue;
      const secs = k.h0 * 3600 + c.t, tick = Math.floor(secs);
      k.sec.rotation.z = -(tick % 60) / 60 * Math.PI * 2;
      k.min.rotation.z = -((secs / 60) % 60) / 60 * Math.PI * 2;
      k.hour.rotation.z = -((secs / 3600) % 12) / 12 * Math.PI * 2;
    }
    // ---- cast + effects ----
    const right = new THREE.Vector3().setFromMatrixColumn(cam.matrixWorld, 0);
    // commuters (street only): instanced billboards, dimmed into the night grade (they are unlit)
    S.crowd.mesh.visible = S.crowd.blobs.visible = d.set === "street";
    if (d.set === "street") S.crowd.update(c.t, camLocal, right, night ? this.crowdNight : this.crowdDay);
    const info: CamInfo = { pos: camLocal, right, sun: sunDir, light: d.light };
    const st: Stage = { places: [], fx: [] };
    d.cast?.(c, info, st);
    this.frustum.setFromProjectionMatrix(this.m4.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    let ai = 0;
    const used: Actor[] = [];
    for (const p of st.places) {
      const s2 = p.scale ?? 1, wx = p.x + O.x, wy = p.y + O.y, wz = p.z + O.z;
      if (!this.frustum.intersectsSphere(this.sph.set(this.v.set(wx, wy + 1.1 * s2, wz), 3.5))) continue;
      const a = this.actor(ai++), [w, h, k] = p.size ?? [300, 500, 0.5];
      a.r = this.pool.req(p.key, w, h, k, p.draw);
      a.mesh.visible = true;
      a.mesh.position.set(wx, wy, wz);
      a.mesh.rotation.set(0, p.yaw ?? Math.atan2(cam.position.x - wx, cam.position.z - wz), p.roll ?? 0);
      a.mesh.scale.set((p.mirror ? -s2 : s2) * (p.sx ?? 1), s2 * (p.sy ?? 1), s2);
      a.mesh.castShadow = L.actorShadow;
      used.push(a);
    }
    for (let i = ai; i < this.actors.length; i++) this.actors[i].mesh.visible = false;
    // real 3D arms: from the card's shoulder joint (design units -> the billboard's plane) to the 3D prop's handle
    let li = 0;
    for (const ln of st.links ?? []) {
      const p = ln.place, s2 = p.scale ?? 1, wx = p.x + O.x, wy = p.y + O.y, wz = p.z + O.z;
      const yaw = p.yaw ?? Math.atan2(cam.position.x - wx, cam.position.z - wz), side = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw));
      const S0 = new THREE.Vector3(wx, wy + (975 - ln.from[1]) * SU * s2 * (p.sy ?? 1), wz).addScaledVector(side, (ln.from[0] - 300) * SU * s2 * (p.sx ?? 1));
      while (this.arms.length <= li) this.arms.push(new Arm3D(this.root));
      this.arms[li++].set(S0, new THREE.Vector3(...ln.to).add(O), side, SU * s2, ln.sleeve, ln.cuff, ln.skin);
    }
    for (let i = li; i < this.arms.length; i++) this.arms[i].hide();
    let fi = 0;
    const fused: Fx[] = [];
    for (const p of st.fx) {
      const wx = p.x + O.x, wy = p.y + O.y, wz = p.z + O.z;
      if (!this.frustum.intersectsSphere(this.sph.set(this.v.set(wx, wy, wz), Math.max(p.w, p.h)))) continue;
      const e2 = this.fx(fi++);
      e2.r = this.pool.req(p.key, p.cw, p.ch, 1, p.draw);
      e2.use(!!p.soft);
      e2.mesh.visible = true;
      e2.mesh.position.set(wx, wy, wz);
      if (p.flat) e2.mesh.rotation.set(-Math.PI / 2, 0, p.rot ?? 0);
      else { e2.mesh.quaternion.copy(cam.quaternion); e2.mesh.rotateZ(p.rot ?? 0); }
      e2.mesh.scale.set(p.w, p.h, 1);
      fused.push(e2);
    }
    for (let i = fi; i < this.fxs.length; i++) this.fxs[i].mesh.visible = false;
    this.pool.flush();
    for (const a of used) a.bind();
    for (const e3 of fused) e3.bind();
    const fp = d.focus?.(c);
    const dof = typeof d.dof === "function" ? d.dof(c) : d.dof ?? 0;
    return {
      focus, light: d.light, cInf: dof,
      focusPt: fp ? new THREE.Vector3(...(fp as V3)).add(O) : undefined,
      // interiors: no concave (crease) lines on the small furniture, the reports' indoor setting
      ink: indoor ? { concaveGain: 0 } : undefined,
    };
  }
}
