import React from "react";
import type { OverlayBlock } from "./types";
import { CenteredTitle } from "./layouts/CenteredTitle";
import { VerseCard } from "./layouts/VerseCard";
import { BulletList } from "./layouts/BulletList";
import { CinematicBody } from "./layouts/CinematicBody";
import { SplitPanel } from "./layouts/SplitPanel";
import { MinimalBody } from "./layouts/MinimalBody";

const LAYOUT_MAP: Record<string, React.FC<{
  texts: OverlayBlock["texts"];
  animations: OverlayBlock["animations"];
  background_css?: string | null;
}>> = {
  centered_title: CenteredTitle,
  verse_card: VerseCard,
  bullet_list: BulletList,
  cinematic_body: CinematicBody,
  split_panel: SplitPanel,
  minimal_body: MinimalBody,
};

interface LayoutRouterProps {
  block: OverlayBlock;
}

export const LayoutRouter: React.FC<LayoutRouterProps> = ({ block }) => {
  const Component = LAYOUT_MAP[block.layout] || MinimalBody;

  // If background_css is set, wrap in a styled div (for HTML_ONLY style)
  if (block.background_css) {
    return (
      <div
        style={{
          width: "100%",
          height: "100%",
          background: block.background_css,
        }}
      >
        <Component
          texts={block.texts}
          animations={block.animations}
          background_css={block.background_css}
        />
      </div>
    );
  }

  return (
    <Component
      texts={block.texts}
      animations={block.animations}
      background_css={block.background_css}
    />
  );
};
