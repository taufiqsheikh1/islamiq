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

export const CinematicBody: React.FC<Props> = ({ texts, animations }) => {
  const frame = useCurrentFrame();

  return (
    <AbsoluteFill
      style={{
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        padding: "80px 140px",
      }}
    >
      {texts.map((t, i) => {
        const anim = animations.find((a) => a.target_index === i);
        const p = anim ? getAnimProgress(anim, frame) : 1;
        const y = (1 - p) * 50;
        return (
          <p
            key={i}
            style={{
              fontSize: 52,
              fontWeight: 700,
              color: "#ffffff",
              textShadow: "0 3px 24px rgba(0,0,0,0.7)",
              opacity: p,
              transform: `translateY(${y}px)`,
              margin: 0,
              lineHeight: 1.5,
              letterSpacing: 1.5,
            }}
          >
            {t.text}
          </p>
        );
      })}
    </AbsoluteFill>
  );
};
