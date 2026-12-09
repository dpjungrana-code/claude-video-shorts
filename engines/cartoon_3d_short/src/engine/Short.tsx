// The film shell (from upstream templates/bridge/Bridge.tsx, mromidev/claude-animated-shorts, MIT).
// One three.js world posed per frame from the story; post chain exactly as the skill's final look:
//   InkPass (world ink lines, own pass) -> lens blur pre + main (thin-lens DOF per shot) ->
//   [bloom (emissive only) + NEUTRAL tone mapping + colour grade] (one merged EffectPass), MSAA 4.
// Every pixel-sized parameter is specified at 1080x1920 and scaled with the output size, so --scale 0.5 QA stills and
// the 1080x1920 final match. Place changes crossfade by stacking a second canvas for the fade frames.
// Generic: a project supplies a `Film` (world factory + layers + flash); overlays (subtitles, watermark, CTA) sit on top.
// Motion graphics (date badges, the stamp slam, speed lines) sit between the picture and the captions; stamp / shake
// accents shake the picture only (captions and the watermark stay steady), zoomed 4 % so no edge ever shows.
import React, { useEffect, useMemo } from "react";
import * as THREE from "three";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { EffectComposer } from "@react-three/postprocessing";
import { BlendFunction, BloomEffect, ToneMappingEffect, ToneMappingMode } from "postprocessing";
import { InkPass, InkOptions, noInkFallback } from "./ink";
import { LensBlur } from "./lensblur";
import { GradeEffect, GRADES, gradeFor } from "./grade";
import { LightName } from "./lights";
import { Timeline, useStoryFrame } from "./timeline";
import { Subtitles, Watermark, CTA } from "./Overlay";
import { Motion, shakeAt } from "./Motion";

/** what a project's world returns after posing a frame */
export type Posed = { focus: THREE.Vector3; light: LightName; cInf: number; focusPt?: THREE.Vector3; ink?: InkOptions };
export interface WorldLike { root: THREE.Object3D; update(id: number, f: number, cam: THREE.PerspectiveCamera, scene: THREE.Scene): Posed }
export type Film = {
  tl: Timeline;
  makeWorld: () => WorldLike;
  layersAt: (f: number) => { id: number; alpha: number }[];
  /** 0..1 white flash over the picture */
  flashAt: (f: number) => number;
  background: string;
};

const INK_DEFAULT: InkOptions = { concaveGain: 0.7 };
/** bloom for emissive sources only (threshold 1.0); its MIP chain is pinned to the 1920-high frame */
const makeBloom = () => {
  const b = new BloomEffect({ blendFunction: BlendFunction.ADD, intensity: 0.55, luminanceThreshold: 1.0, luminanceSmoothing: 0.2, mipmapBlur: true, levels: 6, radius: 0.6 });
  const mip = b.mipmapBlurPass;
  const setSize = mip.setSize.bind(mip);
  mip.setSize = (w: number, h: number) => setSize(Math.round((1920 * w) / Math.max(h, 1)), 1920);
  return b;
};
const fwd = new THREE.Vector3();

const Inner: React.FC<{ id: number; film: Film }> = ({ id, film }) => {
  const f = useStoryFrame(film.tl);
  const { camera, scene } = useThree();
  const world = useMemo(() => film.makeWorld(), [film]);
  const on = film.tl.post ?? {};
  const fx = useMemo(() => ({
    ink: new InkPass(scene, camera as THREE.PerspectiveCamera),
    lens: new LensBlur({ maxCoC: 24, nearScale: 1.2 }),
    bloom: makeBloom(),
    tone: new ToneMappingEffect({ mode: ToneMappingMode.NEUTRAL }),
    grade: new GradeEffect(GRADES.night, 1),
  }), [camera, scene]);
  useEffect(() => () => fx.ink.dispose(), [fx]);
  const post = useMemo(() => {
    // EffectComposer's children are typed Element | Element[] (no nulls): build the enabled chain as a list
    const chain: React.JSX.Element[] = [];
    if (on.ink !== false) chain.push(<primitive key="ink" object={fx.ink} dispose={null} />);
    if (on.lens !== false) chain.push(<primitive key="pre" object={fx.lens.pre} dispose={null} />, <primitive key="lens" object={fx.lens.main} dispose={null} />);
    if (on.bloom !== false) chain.push(<primitive key="bloom" object={fx.bloom} dispose={null} />);
    chain.push(<primitive key="tone" object={fx.tone} dispose={null} />);
    if (on.grade !== false) chain.push(<primitive key="grade" object={fx.grade} dispose={null} />);
    return <EffectComposer multisampling={4}>{chain}</EffectComposer>;
  }, [fx, on.ink, on.lens, on.bloom, on.grade]);
  const cam = camera as THREE.PerspectiveCamera;
  const posed = world.update(id, f, cam, scene);
  noInkFallback(world.root);
  fx.ink.set({ ...INK_DEFAULT, ...(posed.ink ?? {}) });
  // thin-lens focus: distance along the view axis to the shot's focus point (default: the camera's look target)
  cam.getWorldDirection(fwd);
  const fp = (posed.focusPt ?? posed.focus).clone();
  fx.lens.focus = Math.max(0.3, fp.sub(cam.position).dot(fwd));
  fx.lens.cInf = posed.cInf;
  gradeFor(fx.grade, posed.light);
  return (
    <>
      <primitive object={world.root} dispose={null} />
      {post}
    </>
  );
};

const ShotView: React.FC<{ id: number; film: Film; alpha: number }> = ({ id, film, alpha }) => {
  const { width, height } = useVideoConfig();
  const dpr = film.tl.post?.dpr;
  return (
    <AbsoluteFill style={{ opacity: alpha }}>
      <ThreeCanvas width={width} height={height} {...(dpr ? { dpr } : {})} shadows
        gl={{ antialias: false, stencil: false, powerPreference: "high-performance", toneMappingExposure: 1.0 }}
        camera={{ fov: 40, near: 0.1, far: 1500 }}>
        <Inner id={id} film={film} />
      </ThreeCanvas>
    </AbsoluteFill>
  );
};

export const Short: React.FC<{ film: Film }> = ({ film }) => {
  const f = useStoryFrame(film.tl);
  const flash = film.flashAt(f);
  const overlays = film.tl.post?.overlays !== false;
  const [sx, sy] = shakeAt(film.tl, f / film.tl.fps), k = film.tl.width / 1080, shaking = sx !== 0 || sy !== 0;
  return (
    <AbsoluteFill style={{ background: film.background }}>
      <AbsoluteFill style={shaking ? { transform: `translate(${sx * k}px, ${sy * k}px) scale(1.04)` } : undefined}>
        {film.layersAt(f).map((l, i) => <ShotView key={i ? "over" : "base"} id={l.id} film={film} alpha={l.alpha} />)}
      </AbsoluteFill>
      {flash > 0 && <AbsoluteFill style={{ background: "#ffffff", opacity: flash }} />}
      {overlays && <Motion tl={film.tl} />}
      {overlays && <Subtitles tl={film.tl} />}
      {overlays && <CTA tl={film.tl} />}
      {overlays && <Watermark tl={film.tl} />}
    </AbsoluteFill>
  );
};
