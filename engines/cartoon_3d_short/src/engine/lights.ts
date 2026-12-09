// Light presets per look (adapted from upstream templates/bridge/lights.ts, mromidev/claude-animated-shorts, MIT).
// The key light is CAMERA-RELATIVE and frozen per shot (world update): az = degrees from the shot camera's forward axis
// (0 = backlight, +90 = screen right, 180 = behind camera), el = elevation. lit/shade/lift are LINEAR RGB multipliers for
// shade.ts (two-tone world shading). "day" is the upstream preset verbatim. The others follow the measured night and
// interior targets of upstream references/reports (lighting.md 5-7, grade.md 2): night = violet-blue shade (hue ~240),
// median L* ~32, heads stay bright (V ~.98) and take the scene tint; interiors = warm mids, L* ~33, no blown highlights.
// Fog starts far (>= 40 m) and ends far: no milky haze over the night street, the lit windows or the rooms, only
// depth on the distant skyline.
type C3 = [number, number, number];
export type LightName = "day" | "golden" | "night" | "interior" | "office" | "cold" | "stage";
export type LightPreset = {
  az: number; el: number;
  lit: C3; shade: C3; lift: C3; lambert: number; sideK: number; term: number;
  charTint: C3; charShade: number; charGrad: number; bodyGrad: number; sideTint: C3;
  actorShadow: boolean; tail: boolean;
  fog: string; fogNear: number; fogFar: number;
  sunCol: string; sunI: number; sky: string; ground: string; hemiI: number;
  bias: number; normalBias: number;
};
const base = {
  lambert: 0.35, sideK: 0.84, charShade: 0.86, charGrad: 0.07, bodyGrad: 0.2, sunCol: "#fff3e0", sunI: 2.8,
  sky: "#dcecff", ground: "#b49a78", hemiI: 0.55, bias: -0.00025, normalBias: 0.015,
};
export const LIGHTS: Record<LightName, LightPreset> = {
  day: {
    ...base, az: 75, el: 48,
    lit: [1.58, 1.5, 1.33], shade: [0.3, 0.29, 0.36], lift: [0.05, 0.06, 0.11], term: 0.2,
    charTint: [1.0, 0.94, 0.92], sideTint: [0.92, 0.9, 0.96], actorShadow: false, tail: true,
    fog: "#b8d0ec", fogNear: 70, fogFar: 600,
  },
  golden: {
    ...base, az: 6, el: 7,
    lit: [1.5, 0.68, 0.24], shade: [0.15, 0.15, 0.3], lift: [0.04, 0.06, 0.17], term: 0.07,
    charTint: [1.0, 0.78, 0.56], charShade: 0.88, charGrad: 0.1, bodyGrad: 0.25, sideTint: [0.85, 0.8, 0.95],
    actorShadow: true, tail: false, fog: "#efb489", fogNear: 80, fogFar: 600, bias: -0.0006, normalBias: 0.03,
  },
  // street lamps + moon: warm-white key on lit faces, deep violet-blue in shade (ref night shadows hue 239, C 33)
  night: {
    ...base, az: 55, el: 38,
    lit: [1.18, 1.02, 0.9], shade: [0.13, 0.13, 0.36], lift: [0.03, 0.03, 0.12], term: 0.16,
    charTint: [0.86, 0.86, 1.0], charShade: 0.84, sideTint: [0.82, 0.8, 1.0], actorShadow: false, tail: false,
    fog: "#2a2a62", fogNear: 48, fogFar: 340,
  },
  // the 1K apartment at night: warm ceiling lamp, plum shade (ref interior shadows hue 330, mids warm)
  interior: {
    ...base, az: 35, el: 58,
    lit: [1.5, 1.27, 0.98], shade: [0.34, 0.27, 0.38], lift: [0.06, 0.04, 0.08], term: 0.22,
    charTint: [1.0, 0.9, 0.78], sideTint: [0.94, 0.86, 0.92], actorShadow: false, tail: false,
    fog: "#3a2c3c", fogNear: 60, fogFar: 360,
  },
  // the prosecutors office by day: window key from screen right, neutral-cool shade
  office: {
    ...base, az: 80, el: 35,
    lit: [1.52, 1.46, 1.32], shade: [0.36, 0.35, 0.45], lift: [0.05, 0.06, 0.1], term: 0.2,
    charTint: [1.0, 0.96, 0.92], sideTint: [0.9, 0.9, 0.98], actorShadow: false, tail: false,
    fog: "#c8d4e6", fogNear: 70, fogFar: 420,
  },
  // the interrogation room: overhead fluorescent, slightly green-cyan, hard and cold
  cold: {
    ...base, az: 15, el: 70,
    lit: [1.22, 1.34, 1.3], shade: [0.2, 0.25, 0.33], lift: [0.03, 0.05, 0.08], term: 0.18,
    charTint: [0.92, 1.0, 0.98], sideTint: [0.86, 0.92, 0.98], actorShadow: false, tail: false,
    fog: "#1d2a2e", fogNear: 40, fogFar: 240,
  },
  // the verdict stage: one hard top spot, near-black violet shade
  stage: {
    ...base, az: 20, el: 72,
    lit: [1.38, 1.22, 1.0], shade: [0.08, 0.07, 0.18], lift: [0.02, 0.02, 0.07], term: 0.12,
    charTint: [1.0, 0.95, 0.86], charShade: 0.82, sideTint: [0.8, 0.78, 0.95], actorShadow: false, tail: false,
    fog: "#0d0b1c", fogNear: 30, fogFar: 140,
  },
};

/** world look per light: sky stops by elevation (deg), bounce + saturation for shade.ts. Colours are ON-SCREEN targets
 *  under the PBR-Neutral tone map; the world pre-inverts them (shade.ts untone). */
export type WorldLook = { sky: { c: string[]; e: number[] }; bounce: C3; sat: number };
export const LOOK: Record<LightName, WorldLook> = {
  day: { sky: { c: ["#b8d0ec", "#9cbfea", "#6a9fe0", "#4f8cdb", "#3373cc"], e: [0, 3, 8, 16, 40] }, bounce: [0, 0, 0], sat: 1.08 },
  golden: { sky: { c: ["#ffc47c", "#f7ae78", "#e8967c", "#c4848e", "#8a6f8a"], e: [0, 4, 10, 20, 40] }, bounce: [0.04, 0.02, 0], sat: 1.1 },
  // night sky: violet horizon glow over the city, deep indigo overhead (ref night fog #877aea, sky #1849b4-#365296)
  night: { sky: { c: ["#4a3f86", "#33307a", "#1f2463", "#141a4a", "#0b1033"], e: [0, 4, 10, 20, 45] }, bounce: [0.02, 0.01, 0.04], sat: 1.12 },
  interior: { sky: { c: ["#3a3266", "#2a2758", "#1d1d48", "#151638", "#0e0f2a"], e: [0, 4, 10, 20, 45] }, bounce: [0.04, 0.02, 0.0], sat: 1.06 },
  office: { sky: { c: ["#cfe0f2", "#b3cdee", "#8fb5e6", "#6f9fdf", "#4d86d4"], e: [0, 3, 8, 16, 40] }, bounce: [0.02, 0.02, 0.02], sat: 1.04 },
  cold: { sky: { c: ["#2b3a40", "#223035", "#1a262a", "#141d20", "#0e1517"], e: [0, 4, 10, 20, 45] }, bounce: [0, 0.01, 0.01], sat: 0.98 },
  stage: { sky: { c: ["#1b1533", "#140f28", "#0e0b1e", "#0a0816", "#07060f"], e: [0, 4, 10, 20, 45] }, bounce: [0.02, 0.0, 0.03], sat: 1.12 },
};
