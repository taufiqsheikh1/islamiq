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

export const BulletList: React.FC<Props> = ({ texts, animations }) => {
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
        const x = (1 - p) * 40;
        const isTitle = t.style === "title";
        return (
          <div
            key={i}
            style={{
              display: "flex",
              alignItems: "center",
              marginBottom: isTitle ? 32 : 20,
              opacity: p,
              transform: `translateX(${x}px)`,
            }}
          >
            {!isTitle && (
              <span
                style={{
                  width: 12,
                  height: 12,
                  borderRadius: "50%",
                  background: "rgba(245, 215, 142, 0.6)",
                  marginRight: 20,
                  flexShrink: 0,
                }}
              />
            )}
            <span
              style={{
                fontSize: isTitle ? 56 : 42,
                fontWeight: isTitle ? 800 : 600,
                color: isTitle ? "#f5d78e" : "#ffffff",
                textShadow: "0 2px 16px rgba(0,0,0,0.5)",
                lineHeight: 1.4,
              }}
            >
              {t.text}
            </span>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
