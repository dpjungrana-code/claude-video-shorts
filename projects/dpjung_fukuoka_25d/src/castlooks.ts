// The Fukuoka cast as articulated CharacterRig designs (engine rig.ts). Main cast and background commuters share one
// construction, ink weight and face shading, so the crowd never clashes with the actors.
import type { Look } from "../../../engines/cartoon_3d_short/src/engine/rig";

/** the man: messy dark hair, round glasses, warm skin, mustard zip jacket over a white tee, dark jeans, sneakers */
export const L_MAN: Look = {
  name: "man", seed: 11, skin: "#c68a5e", hair: "#16110f", hairStyle: "messy", glasses: "round",
  top: "#d9a12b", topKind: "zip", inner: "#f4f1ea", zip: "#7a5a14", pants: "#2c3a5a", shoes: "#2a2a30", sole: "#f1ece0",
};
/** the girlfriend: neat shoulder-length black bob, red bindi, burgundy zip jacket over a dark top, dark pants, sneakers */
export const L_GF: Look = {
  name: "gf", seed: 23, skin: "#c99068", hair: "#141012", hairStyle: "bob", bindi: true, build: "slim",
  top: "#7e2338", topKind: "zip", inner: "#2a2230", zip: "#d7c3c8", pants: "#2a2a36", shoes: "#3a3040", sole: "#f1ece0",
};
/** the officer: Japanese navy police uniform, silver badge, white shirt + dark tie, duty belt, white gloves, peaked cap */
export const L_COP: Look = {
  name: "cop", seed: 37, skin: "#efc6a0", hair: "#1a1614", hairStyle: "crop",
  top: "#1f2d4f", topKind: "police", inner: "#f4f6fa", tie: "#141a2c", badge: "#d8dde4", belt: "#15151a", gloves: "#f6f6f2",
  cap: { color: "#1d2a48", band: "#0d111c", emblem: "#e8c45a" }, pants: "#1d2740", shoes: "#141418",
};
/** the prosecutor: side-parted dark hair, rectangular glasses, charcoal suit, white shirt, navy tie, gold lapel pin */
export const L_PROS: Look = {
  name: "pros", seed: 41, skin: "#ecc29c", hair: "#1e1a1a", hairStyle: "sidepart", glasses: "rect", build: "stout",
  top: "#3c3f47", topKind: "suit", inner: "#f6f6f2", tie: "#1f2f5a", pin: "#e0b84a", pants: "#34373f", shoes: "#1a1416",
};
/** commuters: dark Japanese business suits and casual coats in the same style */
export const L_CROWD: Look[] = [
  { name: "c0", seed: 51, skin: "#f0c9a4", hair: "#15110f", hairStyle: "short", top: "#262a35", topKind: "suit", inner: "#f1efe8", tie: "#3a5a8a", pants: "#20232c", shoes: "#141416" },
  { name: "c1", seed: 52, skin: "#e9c09a", hair: "#2a2018", hairStyle: "sidepart", glasses: "rect", top: "#1d2130", topKind: "suit", inner: "#eef0f4", tie: "#8a2a3a", pants: "#1a1d27", shoes: "#1a1416" },
  { name: "c2", seed: 53, skin: "#f3d2b2", hair: "#1a1414", hairStyle: "long", build: "slim", top: "#6a5a4c", topKind: "coat", inner: "#efe6d8", pants: "#2c2f38", shoes: "#2a2220" },
  { name: "c3", seed: 54, skin: "#dcb08a", hair: "#3a3a40", hairStyle: "crop", glasses: "round", top: "#2e3344", topKind: "suit", inner: "#f1efe8", tie: "#2f6a4a", pants: "#252a38", shoes: "#141416" },
  { name: "c4", seed: 55, skin: "#efc6a0", hair: "#101010", hairStyle: "messy", top: "#3b4a3e", topKind: "zip", inner: "#e8e4da", zip: "#c9ccd2", pants: "#30333b", shoes: "#202024", sole: "#e8e4da" },
  { name: "c5", seed: 56, skin: "#f5d4b5", hair: "#3a2418", hairStyle: "bun", build: "slim", top: "#24324a", topKind: "cardigan", inner: "#f1ece0", pants: "#1f2a3d", shoes: "#2a2220" },
];
