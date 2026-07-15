import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import type { MotionText, Animation, ItemTiming } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
  item_timing?: ItemTiming[] | null;
}

const ease = (t: number) => {
  const v = Math.min(Math.max(t, 0), 1);
  return v < 0.5 ? 2 * v * v : -1 + (4 - 2 * v) * v;
};

const ANIM_WINDOW = 28;

function computeSizes(stepCount: number, usableW: number) {
  const perItem = usableW / stepCount;
  const baseFrac = 0.50;
  const activeFrac = 0.85;
  const base = Math.round(perItem * baseFrac);
  const active = Math.round(perItem * activeFrac);
  const scale = active / base;
  return { baseSize: base, activeSize: active, activeScale: scale };
}

export const StepProgression: React.FC<Props> = ({
  texts,
  animations,
  background_css,
  item_timing,
}) => {
  const frame = useCurrentFrame();
  const { width: vw } = useVideoConfig();
  const steps = texts.filter((t) => t.style === "step");
  if (steps.length === 0) return null;

  const hasTiming = item_timing && item_timing.length > 0;

  const timingMap: Map<number, number> = new Map();
  if (hasTiming) {
    for (const t of item_timing) {
      timingMap.set(t.text_index, t.start_frame);
    }
  }

  let activeStepIdx = -1;
  for (let i = 0; i < steps.length; i++) {
    const ti = texts.indexOf(steps[i]);
    const startF = timingMap.get(ti);
    if (startF !== undefined && frame >= startF) {
      activeStepIdx = i;
    }
  }

  const n = steps.length;
  const padding = 80;
  const usableW = vw - padding * 2;
  const { baseSize, activeScale } = computeSizes(n, usableW);

  const unitWidth = baseSize;
  const gap = n > 1 ? Math.round((usableW - n * unitWidth) / (n - 1)) : 0;

  const getStepState = (stepIdx: number) => {
    const ti = texts.indexOf(steps[stepIdx]);
    const startF = timingMap.get(ti);
    if (startF === undefined) {
      const anim = animations.find((a) => a.target_index === ti);
      if (!anim) return { progress: 1, state: "active" as const };
      const as = anim.start_frame_from_scene_start;
      const ae = as + anim.duration_frames;
      if (frame >= ae) return { progress: 1, state: "active" as const };
      if (frame <= as) return { progress: 0, state: "future" as const };
      return { progress: (frame - as) / anim.duration_frames, state: "entering" as const };
    }
    if (frame < startF) return { progress: 0, state: "future" as const };
    const elapsed = frame - startF;
    if (elapsed < ANIM_WINDOW) return { progress: elapsed / ANIM_WINDOW, state: "entering" as const };
    if (stepIdx === activeStepIdx) return { progress: 1, state: "active" as const };
    return { progress: 1, state: "past" as const };
  };

  const getLineFill = (stepIdx: number): number => {
    if (stepIdx >= steps.length - 1) return 0;
    const nextTi = texts.indexOf(steps[stepIdx + 1]);
    const nextStart = timingMap.get(nextTi);
    if (nextStart === undefined) return 0;
    if (frame < nextStart) return 0;
    const elapsed = frame - nextStart;
    if (elapsed >= ANIM_WINDOW) return 1;
    return elapsed / ANIM_WINDOW;
  };

  const fs = baseSize / 152;

  return (
    <AbsoluteFill
      style={{
        background: background_css || undefined,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: `60px ${padding}px`,
      }}
    >
      <div
        style={{
          position: "absolute",
          top: "calc(50% - 10px)",
          left: padding + unitWidth / 2,
          right: padding + unitWidth / 2,
          height: 1.5,
          background: "rgba(245,215,142,0.14)",
          zIndex: 0,
        }}
      />

      <div
        style={{
          display: "flex",
          flexDirection: "row",
          alignItems: "flex-start",
          justifyContent: "center",
          gap: 0,
          zIndex: 1,
        }}
      >
        {steps.map((t) => {
          const ti = texts.indexOf(t);
          const stepIdx = steps.indexOf(t);
          const { progress, state } = getStepState(stepIdx);
          const elem = ease(Math.min(progress, 1));

          const isFuture = state === "future";
          const isEntering = state === "entering";
          const isActive = state === "active";
          const isPast = state === "past";

          const scale = isFuture ? 0
            : isEntering ? 0.4 + elem * 0.6
            : isActive ? activeScale
            : 1;

          const opacity = isFuture ? 0
            : isEntering ? elem
            : isPast ? 0.75
            : 1;

          const borderW = isActive ? Math.max(2.5, Math.round(baseSize * 0.025))
            : Math.max(1.5, Math.round(baseSize * 0.014));
          const borderC = isPast ? "rgba(245,215,142,0.42)"
            : isEntering ? `rgba(245,215,142,${0.4 + elem * 0.5})`
            : isActive ? "#f5d78e"
            : "rgba(245,215,142,0.28)";

          const glow = isActive
            ? `0 0 ${Math.round(baseSize * 0.25)}px rgba(245,215,142,0.22)`
            : isEntering
              ? `0 0 ${Math.round(elem * baseSize * 0.18)}px rgba(245,215,142,${elem * 0.18})`
              : "none";

          const numSize = Math.round((isActive ? 52 : 34) * fs);
          const numWeight = isActive ? 900 : 600;
          const numColor = isActive ? "#ffffff" : isPast ? "rgba(245,215,142,0.42)" : "rgba(245,215,142,0.85)";

          const labelSize = Math.round((isActive ? 22 : 16) * fs);
          const labelColor = isActive ? "#ffffff"
            : isPast ? "rgba(255,255,255,0.4)"
            : "rgba(255,255,255,0.65)";

          const lFill = getLineFill(stepIdx);

          return (
            <div
              key={ti}
              style={{
                display: "flex",
                flexDirection: "row",
                alignItems: "flex-start",
                flexShrink: 0,
                width: unitWidth + (stepIdx < n - 1 ? gap : 0),
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: Math.round(baseSize * 0.14),
                  width: unitWidth,
                  opacity,
                  transform: `scale(${scale})`,
                  transformOrigin: "center top",
                  transition: "transform 0.55s ease, opacity 0.45s ease",
                  paddingTop: 4,
                }}
              >
                <div
                  style={{
                    width: baseSize,
                    height: baseSize,
                    borderRadius: "50%",
                    border: `${borderW}px solid ${borderC}`,
                    boxShadow: glow,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    backgroundColor: isActive ? "rgba(245,215,142,0.1)" : "transparent",
                    transition: "all 0.5s ease",
                    flexShrink: 0,
                  }}
                >
                  <span
                    style={{
                      fontSize: numSize,
                      fontWeight: numWeight,
                      color: numColor,
                      fontFamily: "inherit",
                      lineHeight: 1,
                      transition: "all 0.45s ease",
                      textShadow: isActive ? `0 0 ${Math.round(baseSize * 0.15)}px rgba(245,215,142,0.3)` : "none",
                    }}
                  >
                    {String(stepIdx + 1)}
                  </span>
                </div>
                <span
                  style={{
                    fontSize: labelSize,
                    fontWeight: isActive ? 700 : 500,
                    color: labelColor,
                    textAlign: "center",
                    maxWidth: baseSize * 1.5,
                    lineHeight: 1.35,
                    transition: "all 0.45s ease",
                    textShadow: isActive ? "0 1px 8px rgba(0,0,0,0.6)" : "0 1px 3px rgba(0,0,0,0.35)",
                    letterSpacing: isActive ? 0.2 : 0,
                  }}
                >
                  {t.text}
                </span>
              </div>

              {stepIdx < steps.length - 1 && gap > 0 && (
                <svg
                  width={gap}
                  height={baseSize + 4}
                  style={{ flexShrink: 0, marginTop: 4 }}
                >
                  <line x1={0} y1={baseSize / 2} x2={gap} y2={baseSize / 2}
                    stroke="rgba(245,215,142,0.1)" strokeWidth={1.5} />
                  {lFill > 0 && (
                    <line x1={0} y1={baseSize / 2} x2={gap * Math.min(lFill, 1)} y2={baseSize / 2}
                      stroke="rgba(245,215,142,0.4)" strokeWidth={2} />
                  )}
                  {lFill > 0 && lFill < 1 && (
                    <circle cx={gap * lFill} cy={baseSize / 2} r={3.5} fill="rgba(245,215,142,0.6)" />
                  )}
                </svg>
              )}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
