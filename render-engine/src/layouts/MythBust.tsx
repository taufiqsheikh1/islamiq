import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionText, Animation } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
}

const BADGE_BG = "rgba(0,0,0,0.6)";

const easeOut = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

function getAnimProgress(anim: Animation, frame: number): number {
  const start = anim.start_frame_from_scene_start;
  const end = start + anim.duration_frames;
  if (frame >= end) return 1;
  if (frame <= start) return 0;
  return easeOut((frame - start) / anim.duration_frames);
}

export const MythBust: React.FC<Props> = ({ texts, animations, background_css }) => {
  const frame = useCurrentFrame();

  const mythItems = texts.filter((t) => t.style === "myth");
  const truthItems = texts.filter((t) => t.style === "truth");

  const truthStartFrame = truthItems.length > 0
    ? (() => {
        const firstTruth = truthItems[0];
        const anim = animations.find((a) => a.target_index === texts.indexOf(firstTruth));
        return anim ? anim.start_frame_from_scene_start : 0;
      })()
    : 0;

  const truthStarted = frame >= truthStartFrame;

  return (
    <AbsoluteFill
      style={{
        background: background_css || undefined,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
      }}
    >
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 24,
          maxWidth: "85%",
        }}
      >
        {mythItems.map((t) => {
          const idx = texts.indexOf(t);
          const anim = animations.find((a) => a.target_index === idx);
          const p = anim ? getAnimProgress(anim, frame) : 1;
          const y = (1 - p) * -30;

          const truthAfter = frame >= truthStartFrame;
          const dimOpacity = truthAfter ? 0.35 : 1;

          return (
            <div
              key={idx}
              style={{
                opacity: p * dimOpacity,
                transform: `translateY(${y}px)`,
                padding: "20px 36px",
                background: "rgba(200, 60, 60, 0.12)",
                border: "1px solid rgba(200, 60, 60, 0.25)",
                borderRadius: 10,
                position: "relative",
                maxWidth: "90%",
                transition: "opacity 0.6s ease",
              }}
            >
              <div
                style={{
                  position: "absolute",
                  top: -12,
                  left: 24,
                  fontSize: 18,
                  fontWeight: 700,
                  color: "rgba(200, 100, 100, 0.7)",
                  textTransform: "uppercase",
                  letterSpacing: 4,
                  background: BADGE_BG,
                  padding: "2px 12px",
                  borderRadius: 4,
                }}
              >
                ভুল ধারণা
              </div>
              <p
                style={{
                  fontSize: 38,
                  fontWeight: 600,
                  color: "rgba(255, 200, 200, 0.9)",
                  margin: "12px 0 0",
                  textShadow: "0 2px 16px rgba(0,0,0,0.5)",
                  lineHeight: 1.5,
                  textDecoration: truthAfter ? "line-through" : "none",
                  textDecorationColor: "rgba(200, 60, 60, 0.5)",
                  textDecorationThickness: "2px",
                }}
              >
                {t.text}
              </p>
            </div>
          );
        })}
      </div>

      {truthStarted && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 16,
            marginTop: 36,
            maxWidth: "80%",
          }}
        >
          {truthItems.map((t) => {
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
                  padding: "18px 36px",
                  background: "rgba(245, 215, 142, 0.06)",
                  border: "1px solid rgba(245, 215, 142, 0.2)",
                  borderRadius: 10,
                  position: "relative",
                  maxWidth: "90%",
                }}
              >
                <div
                  style={{
                    position: "absolute",
                    top: -12,
                    left: 24,
                    fontSize: 18,
                    fontWeight: 700,
                    color: "rgba(245, 215, 142, 0.7)",
                    textTransform: "uppercase",
                    letterSpacing: 4,
                    background: BADGE_BG,
                    padding: "2px 12px",
                    borderRadius: 4,
                  }}
                >
                  সত্য
                </div>
                <p
                  style={{
                    fontSize: 38,
                    fontWeight: 600,
                    color: "#f5d78e",
                    margin: "12px 0 0",
                    textShadow: "0 2px 16px rgba(0,0,0,0.5)",
                    lineHeight: 1.5,
                  }}
                >
                  {t.text}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </AbsoluteFill>
  );
};
