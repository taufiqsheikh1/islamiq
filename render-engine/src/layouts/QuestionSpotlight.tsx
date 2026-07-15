import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionText, Animation } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
}

const easeOut = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

function getAnimProgress(anim: Animation, frame: number): number {
  const start = anim.start_frame_from_scene_start;
  const end = start + anim.duration_frames;
  if (frame >= end) return 1;
  if (frame <= start) return 0;
  return easeOut((frame - start) / anim.duration_frames);
}

export const QuestionSpotlight: React.FC<Props> = ({ texts, animations, background_css }) => {
  const frame = useCurrentFrame();

  const questionText = texts.find((t) => t.style === "question");
  const answerTexts = texts.filter((t) => t.style !== "question");

  if (!questionText) return null;

  const qAnim = animations.find((a) => a.target_index === texts.indexOf(questionText));
  const qProgress = qAnim ? getAnimProgress(qAnim, frame) : 1;
  const qScale = 0.7 + qProgress * 0.3;

  const questionAppeared = qProgress > 0.4;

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
          marginBottom: questionAppeared && answerTexts.length > 0 ? 40 : 0,
          maxWidth: "85%",
          transform: `scale(${qScale})`,
          opacity: qProgress,
          textAlign: "center",
        }}
      >
        <div
          style={{
            fontSize: 28,
            fontWeight: 700,
            color: "rgba(245,215,142,0.3)",
            marginBottom: 16,
            letterSpacing: 6,
            textTransform: "uppercase",
            opacity: qProgress * 0.6,
          }}
        >
          প্রশ্ন
        </div>
        <p
          style={{
            fontSize: 54,
            fontWeight: 800,
            color: "#ffffff",
            margin: 0,
            lineHeight: 1.4,
            textShadow: `0 0 32px rgba(245,215,142,0.2), 0 4px 24px rgba(0,0,0,0.7)`,
          }}
        >
          {questionText.text}
        </p>
        <div
          style={{
            width: (1 - qProgress) * 300 + 100,
            height: 3,
            margin: "20px auto 0",
            background: `linear-gradient(90deg, transparent, rgba(245,215,142,${qProgress * 0.5}), transparent)`,
            transition: "width 0.4s ease",
            borderRadius: 2,
          }}
        />
      </div>

      {questionAppeared && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 14,
            maxWidth: "80%",
          }}
        >
          {answerTexts.map((t) => {
            const idx = texts.indexOf(t);
            const anim = animations.find((a) => a.target_index === idx);
            const p = anim ? getAnimProgress(anim, frame) : 1;
            const y = (1 - p) * 20;
            return (
              <p
                key={idx}
                style={{
                  fontSize: 38,
                  fontWeight: 500,
                  color: "rgba(255,255,255,0.85)",
                  opacity: p,
                  transform: `translateY(${y}px)`,
                  margin: 0,
                  textAlign: "center",
                  textShadow: "0 2px 12px rgba(0,0,0,0.5)",
                  lineHeight: 1.5,
                }}
              >
                {t.text}
              </p>
            );
          })}
        </div>
      )}
    </AbsoluteFill>
  );
};
