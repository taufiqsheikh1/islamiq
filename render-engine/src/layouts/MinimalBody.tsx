import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionText, Animation } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
}

const easeOut = (t: number) => 1 - Math.pow(1 - t, 3);

function getAnimProgress(anim: Animation, frame: number): number {
  const start = anim.start_frame_from_scene_start;
  const end = start + anim.duration_frames;
  if (frame >= end) return 1;
  if (frame <= start) return 0;
  return easeOut((frame - start) / anim.duration_frames);
}

export const MinimalBody: React.FC<Props> = ({ texts, animations }) => {
  const frame = useCurrentFrame();

  return (
    <AbsoluteFill
      style={{
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        padding: "80px 120px",
      }}
    >
      {texts.map((t, i) => {
        const anim = animations.find((a) => a.target_index === i);
        const p = anim ? getAnimProgress(anim, frame) : 1;
        return (
          <p
            key={i}
            style={{
              fontSize: 44,
              fontWeight: 400,
              color: "rgba(255, 255, 255, 0.85)",
              opacity: p,
              margin: 0,
              lineHeight: 1.6,
              textShadow: "0 1px 8px rgba(0,0,0,0.4)",
            }}
          >
            {t.text}
          </p>
        );
      })}
    </AbsoluteFill>
  );
};
