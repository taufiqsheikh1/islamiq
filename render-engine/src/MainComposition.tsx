import React from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  staticFile,
  useVideoConfig,
} from "remotion";
import { KineticText } from "./templates/KineticText";
import { StaticScene } from "./templates/StaticScene";
import { HtmlOnly } from "./templates/HtmlOnly";
import type { RenderProps, SceneEntry } from "./types";

export const MainComposition: React.FC<RenderProps> = (props) => {
  const { width, height } = useVideoConfig();
  const plan = props.plan;
  if (!plan) {
    return (
      <AbsoluteFill style={{ width, height, backgroundColor: "#0b0f19" }}>
        <div style={{ color: "white", padding: 40 }}>No production plan provided.</div>
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ width, height, backgroundColor: "#0b0f19" }}>
      <Audio src={staticFile(plan.meta.audio_path)} />
      {plan.scenes.map((scene: SceneEntry) => {
        const key = `scene-${scene.id}`;
        return (
          <Sequence
            key={key}
            from={scene.start_frame}
            durationInFrames={scene.duration_frames}
          >
            {scene.modality === "STATIC_IMAGE" && scene.base_image && (
              <StaticScene imageSrc={staticFile(scene.base_image)} />
            )}
            {scene.modality === "HTML_ONLY" && scene.motion && (
              <HtmlOnly blueprint={scene.motion} />
            )}
            {scene.modality === "HYBRID_HTML" && scene.motion && (
              <>
                {scene.base_image && <StaticScene imageSrc={staticFile(scene.base_image)} />}
                <KineticText blueprint={scene.motion} />
              </>
            )}
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
