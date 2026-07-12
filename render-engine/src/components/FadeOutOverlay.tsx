import React from "react";
import { useCurrentFrame } from "remotion";

interface FadeOutOverlayProps {
  totalFrames: number;
  fadeFrames: number;
  children: React.ReactNode;
}

export const FadeOutOverlay: React.FC<FadeOutOverlayProps> = ({
  totalFrames,
  fadeFrames,
  children,
}) => {
  const frame = useCurrentFrame();

  if (!totalFrames || !fadeFrames) {
    return <>{children}</>;
  }

  const remaining = totalFrames - frame;
  let opacity = 1;
  if (remaining < fadeFrames) {
    opacity = remaining / fadeFrames;
  }

  const eased = Math.max(0, 1 - Math.pow(1 - Math.max(opacity, 0), 2));

  return (
    <div style={{ opacity: eased, width: "100%", height: "100%" }}>
      {children}
    </div>
  );
};
