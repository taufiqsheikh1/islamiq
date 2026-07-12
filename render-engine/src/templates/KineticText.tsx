import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionBlueprint, MotionText, Animation } from "../types";

interface KineticTextProps {
  blueprint: MotionBlueprint;
}

const STYLE_MAP: Record<MotionText["style"], React.CSSProperties> = {
  title: {
    fontSize: 72,
    fontWeight: 800,
    color: "#f5d78e",
    textAlign: "center",
    textShadow: "0 4px 24px rgba(0,0,0,0.6)",
    marginBottom: 24,
  },
  body: {
    fontSize: 48,
    fontWeight: 500,
    color: "#ffffff",
    textAlign: "center",
    textShadow: "0 2px 16px rgba(0,0,0,0.5)",
    marginBottom: 18,
  },
  arabic: {
    fontSize: 64,
    fontWeight: 700,
    color: "#e8f0e8",
    textAlign: "center",
    direction: "rtl",
    fontFamily: "'Amiri', 'Scheherazade New', serif",
    textShadow: "0 3px 20px rgba(0,0,0,0.6)",
    marginBottom: 20,
  },
  translation: {
    fontSize: 40,
    fontWeight: 500,
    color: "#d4e0d4",
    textAlign: "center",
    fontStyle: "italic",
    textShadow: "0 2px 14px rgba(0,0,0,0.5)",
    marginBottom: 18,
  },
  bullet: {
    fontSize: 44,
    fontWeight: 600,
    color: "#ffffff",
    textAlign: "left",
    textShadow: "0 2px 14px rgba(0,0,0,0.5)",
    marginBottom: 14,
  },
};

function getAnimStyle(anim: Animation, frame: number): React.CSSProperties {
  const start = anim.start_frame_from_scene_start;
  const end = start + anim.duration_frames;
  let progress = 0;
  if (frame >= end) {
    progress = 1;
  } else if (frame > start) {
    progress = (frame - start) / anim.duration_frames;
  }
  // Ease out cubic
  const eased = 1 - Math.pow(1 - progress, 3);

  switch (anim.type) {
    case "fadeIn":
      return { opacity: eased };
    case "slideUp":
      const yUp = (1 - eased) * 60;
      return { opacity: eased, transform: `translateY(${yUp}px)` };
    case "slideDown":
      const yDown = (1 - eased) * -60;
      return { opacity: eased, transform: `translateY(${yDown}px)` };
    case "scaleIn":
      const scale = 0.8 + eased * 0.2;
      return { opacity: eased, transform: `scale(${scale})` };
    case "typewriter":
      return { opacity: eased };
    default:
      return { opacity: eased };
  }
}

export const KineticText: React.FC<KineticTextProps> = ({ blueprint }) => {
  const frame = useCurrentFrame();

  return (
    <AbsoluteFill
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
        boxSizing: "border-box",
      }}
    >
      {blueprint.texts.map((text, idx) => {
        const anim = blueprint.animations.find((a) => a.target_index === idx);
        const animStyle = anim ? getAnimStyle(anim, frame) : { opacity: 1 };
        return (
          <div
            key={idx}
            style={{
              ...STYLE_MAP[text.style],
              ...animStyle,
              maxWidth: "100%",
              lineHeight: 1.4,
            }}
          >
            {text.text}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
