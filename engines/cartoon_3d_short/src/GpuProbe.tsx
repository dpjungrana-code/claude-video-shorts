// GPU probe: which WebGL renderer does Remotion's Chrome really get? Reads WEBGL_debug_renderer_info in the same
// browser and flags the render uses, logs it (render.mjs gpu catches the "GPU_RENDERER=" console line) and draws it.
import React, { useState } from "react";
import { AbsoluteFill } from "remotion";

const probe = () => {
  try {
    const c = document.createElement("canvas");
    const gl = (c.getContext("webgl2") || c.getContext("webgl")) as WebGLRenderingContext | null;
    if (!gl) return { renderer: "NO WEBGL CONTEXT", vendor: "", version: "" };
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = String(ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
    const vendor = String(ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR));
    return { renderer, vendor, version: String(gl.getParameter(gl.VERSION)) };
  } catch (e) {
    return { renderer: "ERROR " + (e as Error).message, vendor: "", version: "" };
  }
};

export const GpuProbe: React.FC = () => {
  const [info] = useState(() => {
    const r = probe();
    console.log("GPU_RENDERER=" + JSON.stringify(r));
    return r;
  });
  return (
    <AbsoluteFill style={{ background: "#101018", color: "#fff", fontSize: 28, padding: 40, fontFamily: "sans-serif" }}>
      <div>{info.vendor}</div><div>{info.renderer}</div><div>{info.version}</div>
    </AbsoluteFill>
  );
};
