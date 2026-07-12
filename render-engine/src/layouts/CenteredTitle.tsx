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

export const CenteredTitle: React.FC<Props> = ({ texts, animations }) => {
  const frame = useCurrentFrame();

  return (
    <AbsoluteFill
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
      }}
    >
      {texts.map((t, i) => {
        const anim = animations.find((a) => a.target_index === i);
        const p = anim ? getAnimProgress(anim, frame) : 1;
        const y = (1 - p) * 40;
        return (
          <h1
            key={i}
            style={{
              fontSize: 80,
              fontWeight: 800,
              color: "#f5d78e",
              textAlign: "center",
              textShadow: "0 4px 32px rgba(0,0,0,0.7)",
              opacity: p,
              transform: `translateY(${y}px)`,
              margin: 0,
              lineHeight: 1.3,
              letterSpacing: 2,
            }}
          >
            {t.text}
          </h1>
        );
      })}
    </AbsoluteFill>
  );
};
