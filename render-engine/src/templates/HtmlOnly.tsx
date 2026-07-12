import React from "react";
import { AbsoluteFill } from "remotion";
import { KineticText } from "./KineticText";
import type { MotionBlueprint } from "../types";

interface HtmlOnlyProps {
  blueprint: MotionBlueprint;
}

export const HtmlOnly: React.FC<HtmlOnlyProps> = ({ blueprint }) => {
  const bg = blueprint.background_css || "linear-gradient(135deg, #0b0f19 0%, #1a1f2e 100%)";

  return (
    <AbsoluteFill
      style={{
        background: bg,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
      }}
    >
      <KineticText blueprint={blueprint} />
    </AbsoluteFill>
  );
};
