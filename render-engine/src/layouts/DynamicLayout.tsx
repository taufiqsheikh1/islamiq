import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type { MotionText, Animation, ItemTiming } from "../types";

interface Props {
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
  item_timing?: ItemTiming[] | null;
  container_css?: string | null;
}

function cssToStyle(css: string): Record<string, string> {
  if (!css) return {};
  const style: Record<string, string> = {};
  css.split(";").forEach((decl) => {
    const colon = decl.indexOf(":");
    if (colon === -1) return;
    const prop = decl.slice(0, colon).trim();
    const val = decl.slice(colon + 1).trim();
    if (!prop || !val) return;
    const camel = prop.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    style[camel] = val;
  });
  return style;
}

export const DynamicLayout: React.FC<Props> = ({
  texts,
  container_css,
}) => {
  const frame = useCurrentFrame();

  const wrapperStyle = container_css ? cssToStyle(container_css) : undefined;

  return (
    <AbsoluteFill
      style={
        wrapperStyle || {
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "80px 120px",
        }
      }
    >
      {texts.map((t, i) => {
        const itemStyle = (t as any).css ? cssToStyle((t as any).css) : {};
        const delayFrames = t.delay_frames || 0;
        const visible = frame >= delayFrames;
        const fadeProgress = Math.min(
          (frame - delayFrames) / 15,
          1
        );

        return (
          <div
            key={i}
            style={{
              ...itemStyle,
              opacity: visible ? fadeProgress : 0,
            }}
          >
            {t.text}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
