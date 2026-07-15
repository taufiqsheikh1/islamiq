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

const LEFT_BG = "rgba(20, 25, 45, 0.60)";
const RIGHT_BG = "rgba(35, 30, 20, 0.60)";
const DIVIDER_COLOR = "rgba(245, 215, 142, 0.2)";
const LEFT_ACCENT = "rgba(100, 140, 200, 0.6)";
const RIGHT_ACCENT = "rgba(245, 215, 142, 0.6)";

const ColumnItem: React.FC<{
  text: string;
  state: number;
  side: "left" | "right";
}> = ({ text, state, side }) => {
  const ease = easeOut(Math.min(state, 1));
  const entering = state < 1;
  const slideX = side === "left" ? (1 - ease) * -50 : (1 - ease) * 50;
  const opacity = entering ? ease : 1;
  const accent = side === "left" ? LEFT_ACCENT : RIGHT_ACCENT;

  return (
    <div
      style={{
        opacity,
        transform: `translateX(${slideX}px)`,
        padding: "12px 18px",
        marginBottom: 12,
        borderLeft: `3px solid ${accent}`,
        borderRadius: "0 6px 6px 0",
        background:
          side === "left"
            ? "rgba(100, 140, 200, 0.04)"
            : "rgba(245, 215, 142, 0.03)",
      }}
    >
      <p
        style={{
          fontSize: 32,
          fontWeight: 600,
          color: "#ffffff",
          margin: 0,
          lineHeight: 1.4,
          textShadow: "0 2px 10px rgba(0,0,0,0.5)",
        }}
      >
        {text}
      </p>
    </div>
  );
};

export const ContrastSplit: React.FC<Props> = ({
  texts,
  animations,
  background_css,
  item_timing,
}) => {
  const frame = useCurrentFrame();

  const leftItems = texts.filter((t) => t.style === "left");
  const rightItems = texts.filter((t) => t.style === "right");
  const hasTiming = item_timing && item_timing.length > 0;

  const getItemState = (item: MotionText): number => {
    if (!hasTiming) {
      const anim = animations.find((a) => a.target_index === texts.indexOf(item));
      if (!anim) return 1;
      const start = anim.start_frame_from_scene_start;
      const end = start + anim.duration_frames;
      if (frame >= end) return 1;
      if (frame <= start) return 0;
      return (frame - start) / anim.duration_frames;
    }

    const timing = item_timing.find(
      (t) => t.text_index === texts.indexOf(item)
    );
    if (!timing) return 1;
    if (frame < timing.start_frame) return 0;
    const elapsed = frame - timing.start_frame;
    if (elapsed >= ANIM_WINDOW) return 1;
    return elapsed / ANIM_WINDOW;
  };

  const anyVisible =
    [...leftItems, ...rightItems].some((t) => getItemState(t) > 0);

  return (
    <AbsoluteFill
      style={{
        background: background_css || undefined,
        display: "flex",
        flexDirection: "row",
        alignItems: "stretch",
        padding: 60,
        gap: 0,
      }}
    >
      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "20px 28px 20px 36px",
          background: LEFT_BG,
          borderRadius: "12px 0 0 12px",
          opacity: leftItems.length > 0 ? 1 : 0,
        }}
      >
        <div
          style={{
            fontSize: 22,
            fontWeight: 700,
            color: "rgba(200, 210, 240, 0.45)",
            marginBottom: 18,
            textTransform: "uppercase",
            letterSpacing: 4,
            opacity: anyVisible ? 0.8 : 0,
            transition: "opacity 0.5s",
          }}
        >
          দাবি / ভুল ধারণা
        </div>
        {leftItems.map((t) => {
          const state = getItemState(t);
          if (state <= 0) return null;
          return (
            <ColumnItem
              key={texts.indexOf(t)}
              text={t.text}
              state={state}
              side="left"
            />
          );
        })}
      </div>

      <div
        style={{
          width: 4,
          alignSelf: "stretch",
          background: DIVIDER_COLOR,
          margin: "0 20px",
          boxShadow: anyVisible
            ? "0 0 12px rgba(245,215,142,0.15)"
            : "none",
          transition: "box-shadow 0.5s ease",
          borderRadius: 2,
        }}
      />

      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "20px 36px 20px 28px",
          background: RIGHT_BG,
          borderRadius: "0 12px 12px 0",
          opacity: rightItems.length > 0 ? 1 : 0,
        }}
      >
        <div
          style={{
            fontSize: 22,
            fontWeight: 700,
            color: "rgba(245,215,142,0.45)",
            marginBottom: 18,
            textTransform: "uppercase",
            letterSpacing: 4,
            opacity: anyVisible ? 0.8 : 0,
            transition: "opacity 0.5s",
          }}
        >
          বাস্তবতা / সঠিক পথ
        </div>
        {rightItems.map((t) => {
          const state = getItemState(t);
          if (state <= 0) return null;
          return (
            <ColumnItem
              key={texts.indexOf(t)}
              text={t.text}
              state={state}
              side="right"
            />
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
