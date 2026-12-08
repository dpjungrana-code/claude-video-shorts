// Compositions of this engine. The default props are a committed, voice-free ESTIMATE of the timeline (pipeline.py
// prepare --estimate) so the Studio and bundle work without media; real renders pass the Whisper-aligned timeline.json.
import React from "react";
import { Composition } from "remotion";
import { Timeline } from "./engine/timeline";
import { GpuProbe } from "./GpuProbe";
import { Fukuoka, calculateMetadata } from "../../../projects/dpjung_fukuoka_25d/src/Fukuoka";
import fukuokaDefault from "../../../projects/dpjung_fukuoka_25d/timeline.default.json";

export const Root: React.FC = () => (
  <>
    <Composition id="DpjFukuoka25D" component={Fukuoka} defaultProps={fukuokaDefault as unknown as Timeline}
      calculateMetadata={calculateMetadata} durationInFrames={(fukuokaDefault as unknown as Timeline).frames} fps={30} width={1080} height={1920} />
    <Composition id="GpuProbe" component={GpuProbe} durationInFrames={1} fps={30} width={640} height={240} />
  </>
);
