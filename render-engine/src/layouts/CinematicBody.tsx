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
const ANIM_WINDOW = 26;

export const CinematicBody: React.FC<Props> = ({
  texts,
  animations,
  background_css,
  item_timing,
}) => {
  const frame = useCurrentFrame();
  const hasTiming = item_timing && item_timing.length > 0;

  let activeIdx = -1;
  if (hasTiming) {
    for (let i = 0; i < texts.length; i++) {
      const t = item_timing.find((it) => it.text_index === i);
      if (t && frame >= t.start_frame) activeIdx = i;
    }
  }

  const getItemState = (idx: number): { progress: number; state: "future" | "entering" | "active" | "past" } => {
    if (!hasTiming) {
      const anim = animations.find((a) => a.target_index === idx);
      if (!anim) return { progress: 1, state: "active" };
      const start = anim.start_frame_from_scene_start;
      const end = start + anim.duration_frames;
      if (frame >= end) return { progress: 1, state: "active" };
      if (frame <= start) return { progress: 0, state: "future" };
      return { progress: (frame - start) / anim.duration_frames, state: "entering" };
    }
    const timing = item_timing.find((t) => t.text_index === idx);
    if (!timing) return { progress: 1, state: "active" };
    if (frame < timing.start_frame) return { progress: 0, state: "future" };
    const elapsed = frame - timing.start_frame;
    if (elapsed >= ANIM_WINDOW) {
      if (idx === activeIdx) return { progress: 1, state: "active" };
      return { progress: 1, state: "past" };
    }
    return { progress: elapsed / ANIM_WINDOW, state: "entering" };
  };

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
        const { progress, state } = getItemState(i);
        if (state === "future") return null;
        const ease = easeOut(Math.min(progress, 1));
        const opacity = state === "past" ? 0.55 : ease;
        const y = (1 - ease) * 50;
        const isBold = t.style === "title";
        return (
          <p
            key={i}
            style={{
              fontSize: isBold ? 56 : 48,
              fontWeight: isBold ? 800 : 600,
              color: isBold ? "#f5d78e" : state === "past" ? "rgba(255,255,255,0.5)" : "#ffffff",
              textShadow: isBold
                ? "0 3px 24px rgba(0,0,0,0.7)"
                : "0 2px 16px rgba(0,0,0,0.6)",
              opacity,
              transform: `translateY(${y}px)`,
              margin: "6px 0",
              lineHeight: 1.5,
              letterSpacing: isBold ? 1.5 : 0.8,
              transition: "opacity 0.45s ease, color 0.45s ease",
            }}
          >
            {t.text}
          </p>
        );
      })}
    </AbsoluteFill>
  );
};
