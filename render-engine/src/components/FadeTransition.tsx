import React from "react";
import { useCurrentFrame } from "remotion";
import type { TransitionSpec } from "../types";

interface FadeTransitionProps {
  transition: TransitionSpec;
  children: React.ReactNode;
}

export const FadeTransition: React.FC<FadeTransitionProps> = ({
  transition,
  children,
}) => {
  const frame = useCurrentFrame();

  if (transition.type === "cut") {
    return <>{children}</>;
  }

  const frames = transition.frames;
  let opacity = 1;

  // Fade in from 0 to 1 over the first `frames` frames
  if (frame < frames) {
    opacity = frame / frames;
  }

  // Fade out: opacity goes 1 -> 0 in the last `frames` of the block.
  // Caller must tell us total frames OR we use a wrapper that knows.
  // Since we don't have duration here, fade-out is handled at the composition level.
  // We only handle fade-in here. Fade-out is managed by the parent Sequence+opacity.

  const eased = opacity < 0.01 ? 0 : 1 - Math.pow(1 - Math.min(opacity, 1), 2);

  return (
    <div style={{ opacity: eased, width: "100%", height: "100%" }}>
      {children}
    </div>
  );
};
