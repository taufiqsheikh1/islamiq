import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

interface StaticSceneProps {
  imageSrc: string;
}

export const StaticScene: React.FC<StaticSceneProps> = ({ imageSrc }) => {
  const frame = useCurrentFrame();
  const zoom = 1 + frame * 0.0002; // very slow Ken Burns zoom

  return (
    <AbsoluteFill>
      <img
        src={imageSrc}
        alt=""
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          transform: `scale(${zoom})`,
          transformOrigin: "center center",
        }}
      />
    </AbsoluteFill>
  );
};
