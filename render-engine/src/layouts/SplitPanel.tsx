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

export const SplitPanel: React.FC<Props> = ({ texts, animations }) => {
  const frame = useCurrentFrame();
  const mid = Math.ceil(texts.length / 2);
  const left = texts.slice(0, mid);
  const right = texts.slice(mid);

  return (
    <AbsoluteFill
      style={{
        display: "flex",
        flexDirection: "row",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
        gap: 60,
      }}
    >
      {[left, right].map((col, colIdx) => (
        <div
          key={colIdx}
          style={{
            flex: 1,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 20,
          }}
        >
          {col.map((t) => {
            const idx = texts.indexOf(t);
            const anim = animations.find((a) => a.target_index === idx);
            const p = anim ? getAnimProgress(anim, frame) : 1;
            const y = (1 - p) * 30;
            return (
              <div
                key={idx}
                style={{
                  opacity: p,
                  transform: `translateY(${y}px)`,
                  padding: "18px 32px",
                  background: "rgba(245, 215, 142, 0.06)",
                  borderLeft: "3px solid rgba(245, 215, 142, 0.4)",
                  borderRadius: 8,
                  width: "100%",
                }}
              >
                <p
                  style={{
                    fontSize: 38,
                    fontWeight: 600,
                    color: "#ffffff",
                    textShadow: "0 2px 12px rgba(0,0,0,0.5)",
                    margin: 0,
                    lineHeight: 1.4,
                  }}
                >
                  {t.text}
                </p>
              </div>
            );
          })}
        </div>
      ))}
    </AbsoluteFill>
  );
};
