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

const GOLD = "rgba(245, 215, 142, 0.95)";
const RING_SIZE = 260;

const BN_DIGITS = ["০", "১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯"];

function bnToNum(s: string): number {
  let out = "";
  for (const ch of s) {
    const idx = BN_DIGITS.indexOf(ch);
    out += idx >= 0 ? String(idx) : ch;
  }
  return parseInt(out, 10) || 0;
}

function numToBn(n: number): string {
  return String(n).split("").map((d) => BN_DIGITS[parseInt(d, 10)] || d).join("");
}

export const StatCallout: React.FC<Props> = ({ texts, animations, background_css }) => {
  const frame = useCurrentFrame();

  const statText = texts.find((t) => t.style === "stat");
  const detailTexts = texts.filter((t) => t.style !== "stat");

  if (!statText) return null;

  const statAnim = animations.find((a) => a.target_index === texts.indexOf(statText));
  const statProgress = statAnim ? getAnimProgress(statAnim, frame) : 1;
  const ringScale = 0.5 + statProgress * 0.5;
  const textScale = 0.6 + statProgress * 0.4;

  const numericMatch = statText.text.match(/[0-9\u09E6-\u09EF,]+/);
  const rawMatch = numericMatch ? numericMatch[0] : "";
  const numericValue = bnToNum(rawMatch);
  const hasNumber = rawMatch.length > 0;
  const labelPart = hasNumber ? statText.text.replace(rawMatch, "").trim() : statText.text;

  const displayedDigits =
    statProgress >= 1
      ? (hasNumber ? rawMatch : statText.text)
      : hasNumber
        ? (numericValue > 0 ? numToBn(Math.floor(numericValue * statProgress)) : rawMatch)
        : statText.text;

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
          position: "relative",
          width: RING_SIZE,
          height: RING_SIZE,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <div
          style={{
            position: "absolute",
            width: RING_SIZE,
            height: RING_SIZE,
            borderRadius: "50%",
            border: `4px solid ${GOLD}`,
            opacity: 0.15 + statProgress * 0.25,
            transform: `scale(${ringScale})`,
          }}
        />
        <div
          style={{
            position: "absolute",
            width: RING_SIZE - 40,
            height: RING_SIZE - 40,
            borderRadius: "50%",
            border: `2px solid ${GOLD}`,
            opacity: 0.1 + statProgress * 0.15,
            transform: `scale(${ringScale * 1.15})`,
          }}
        />

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            transform: `scale(${textScale})`,
            zIndex: 2,
          }}
        >
          <span
            style={{
              fontSize: hasNumber
                ? (String(numericValue).length <= 2 ? 120 : String(numericValue).length <= 3 ? 96 : 72)
                : 72,
              fontWeight: 900,
              color: GOLD,
              textShadow: `0 0 40px rgba(245,215,142,0.4), 0 4px 24px rgba(0,0,0,0.6)`,
              lineHeight: 1,
              fontFamily: "inherit",
            }}
          >
            {displayedDigits}
          </span>
          {labelPart && (
            <span
              style={{
                fontSize: 36,
                fontWeight: 600,
                color: GOLD,
                opacity: 0.8,
                marginTop: 8,
                textShadow: "0 2px 12px rgba(0,0,0,0.5)",
                textAlign: "center",
              }}
            >
              {labelPart}
            </span>
          )}
        </div>
      </div>

      {detailTexts.map((t) => {
        const idx = texts.indexOf(t);
        const anim = animations.find((a) => a.target_index === idx);
        const p = anim ? getAnimProgress(anim, frame) : 1;
        const y = (1 - p) * 30;
        return (
          <p
            key={idx}
            style={{
              fontSize: 40,
              fontWeight: 500,
              color: "rgba(255,255,255,0.8)",
              opacity: p,
              transform: `translateY(${y}px)`,
              marginTop: 24,
              textAlign: "center",
              maxWidth: "80%",
              textShadow: "0 2px 16px rgba(0,0,0,0.5)",
              lineHeight: 1.5,
            }}
          >
            {t.text}
          </p>
        );
      })}
    </AbsoluteFill>
  );
};
