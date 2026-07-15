import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionText, Animation, ItemTiming } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
  item_timing?: ItemTiming[] | null;
}

const easeOut = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);
const ANIM_WINDOW = 24;

export const BulletList: React.FC<Props> = ({
  texts,
  animations,
  background_css,
  item_timing,
}) => {
  const frame = useCurrentFrame();
  const hasTiming = item_timing && item_timing.length > 0;

  // Find the most recently activated item index
  let activeIdx = -1;
  for (let i = 0; i < texts.length; i++) {
    const timing = hasTiming ? item_timing.find((t) => t.text_index === i) : undefined;
    const startF = timing?.start_frame;
    if (startF !== undefined && frame >= startF) {
      activeIdx = i;
    }
  }
  if (activeIdx === -1 && !hasTiming) {
    // fallback: use animation stagger
    for (let i = texts.length - 1; i >= 0; i--) {
      const anim = animations.find((a) => a.target_index === i);
      if (anim && frame >= anim.start_frame_from_scene_start + anim.duration_frames) {
        activeIdx = i;
        break;
      }
    }
  }

  const getItemState = (idx: number): { progress: number; past: boolean; future: boolean } => {
    if (!hasTiming) {
      const anim = animations.find((a) => a.target_index === idx);
      if (!anim) return { progress: 1, past: idx < activeIdx, future: false };
      const start = anim.start_frame_from_scene_start;
      const end = start + anim.duration_frames;
      if (frame >= end) return { progress: 1, past: idx < activeIdx, future: false };
      if (frame <= start) return { progress: 0, past: false, future: true };
      return { progress: (frame - start) / anim.duration_frames, past: false, future: false };
    }

    const timing = item_timing.find((t) => t.text_index === idx);
    if (!timing) return { progress: 1, past: idx < activeIdx, future: false };
    if (frame < timing.start_frame) return { progress: 0, past: false, future: true };
    const elapsed = frame - timing.start_frame;
    if (elapsed >= ANIM_WINDOW) return { progress: 1, past: idx < activeIdx, future: false };
    return { progress: elapsed / ANIM_WINDOW, past: false, future: false };
  };

  return (
    <AbsoluteFill
      style={{
        background: background_css || undefined,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        padding: "80px 120px",
      }}
    >
      {texts.map((t, i) => {
        const { progress, past, future } = getItemState(i);
        if (future) return null;
        const ease = easeOut(Math.min(progress, 1));
        const x = (1 - ease) * 30;
        const opacity = past ? 0.55 : ease;
        const isTitle = t.style === "title";
        const dimColor = past && !isTitle;
        return (
          <div
            key={i}
            style={{
              display: "flex",
              alignItems: "center",
              marginBottom: isTitle ? 28 : 16,
              opacity,
              transform: `translateX(${x}px)`,
              transition: "opacity 0.45s ease",
            }}
          >
            {!isTitle && (
              <span
                style={{
                  width: 10,
                  height: 10,
                  borderRadius: "50%",
                  background: dimColor ? "rgba(245, 215, 142, 0.25)" : "rgba(245, 215, 142, 0.5)",
                  marginRight: 18,
                  flexShrink: 0,
                  transition: "background 0.45s ease",
                }}
              />
            )}
            <span
              style={{
                fontSize: isTitle ? 52 : 40,
                fontWeight: isTitle ? 800 : 600,
                color: dimColor ? "rgba(255,255,255,0.45)" : isTitle ? "#f5d78e" : "#ffffff",
                textShadow: "0 2px 14px rgba(0,0,0,0.5)",
                lineHeight: 1.4,
                transition: "color 0.45s ease",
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
