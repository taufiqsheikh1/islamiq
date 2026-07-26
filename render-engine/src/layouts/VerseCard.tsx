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

export const VerseCard: React.FC<Props> = ({ texts, animations }) => {
  const frame = useCurrentFrame();

  const arabicText = texts.find((t) => t.style === "arabic");
  const others = texts.filter((t) => t.style !== "arabic");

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
      {/* Arabic verse in a styled card */}
      {arabicText && (
        (() => {
          const anim = animations.find((a) => a.target_index === texts.indexOf(arabicText));
          const p = anim ? getAnimProgress(anim, frame) : 1;
          const scale = 0.92 + p * 0.08;
          return (
            <div
              style={{
                background: "rgba(245, 215, 142, 0.08)",
                border: "1px solid rgba(245, 215, 142, 0.2)",
                borderRadius: 16,
                padding: "32px 56px",
                marginBottom: 28,
                opacity: p,
                transform: `scale(${scale})`,
                maxWidth: "90%",
              }}
            >
              <p
                style={{
                  fontSize: 60,
                  fontWeight: 700,
                  color: "#e8f0e8",
                  textAlign: "center",
                  direction: "rtl",
                  fontFamily: "'Amiri', 'Scheherazade New', serif",
                  margin: 0,
                  lineHeight: 1.8,
                  textShadow: "0 2px 16px rgba(0,0,0,0.5)",
                }}
              >
                {arabicText.text}
              </p>
            </div>
          );
        })()
      )}

      {/* Translation / reference below */}
      {others.map((t) => {
        const idx = texts.indexOf(t);
        const anim = animations.find((a) => a.target_index === idx);
        const p = anim ? getAnimProgress(anim, frame) : 1;
        const y = (1 - p) * 30;
        const isRef = t.style === "reference";
        return (
          <p
            key={idx}
            style={{
              fontSize: isRef ? 26 : t.style === "title" ? 36 : 32,
              fontWeight: isRef ? 400 : t.style === "title" ? 700 : 500,
              color: isRef ? "rgba(245, 215, 142, 0.7)" : t.style === "title" ? "#f5d78e" : "#d4e0d4",
              textAlign: "center",
              fontStyle: t.style === "translation" ? "italic" : "normal",
              letterSpacing: isRef ? "2px" : "normal",
              opacity: p,
              transform: `translateY(${y}px)`,
              margin: isRef ? "12px 0 4px" : "4px 0",
              lineHeight: 1.5,
              textShadow: "0 2px 12px rgba(0,0,0,0.5)",
            }}
          >
            {t.text}
          </p>
        );
      })}
    </AbsoluteFill>
  );
};
