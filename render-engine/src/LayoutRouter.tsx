import React from "react";
import type { OverlayBlock, ItemTiming } from "./types";
import { VerseCard } from "./layouts/VerseCard";
import { MinimalBody } from "./layouts/MinimalBody";
import { DynamicLayout } from "./layouts/DynamicLayout";

interface LayoutProps {
  texts: OverlayBlock["texts"];
  animations: OverlayBlock["animations"];
  background_css?: string | null;
  item_timing?: ItemTiming[] | null;
  container_css?: string | null;
}

const LAYOUT_MAP: Record<string, React.FC<LayoutProps>> = {
  verse_card: VerseCard,
  dynamic: DynamicLayout,
};

interface LayoutRouterProps {
  block: OverlayBlock;
}

export const LayoutRouter: React.FC<LayoutRouterProps> = ({ block }) => {
  const Component = LAYOUT_MAP[block.layout] || MinimalBody;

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
          item_timing={block.item_timing}
          container_css={block.container_css}
        />
      </div>
    );
  }

  return (
    <Component
      texts={block.texts}
      animations={block.animations}
      background_css={block.background_css}
      item_timing={block.item_timing}
      container_css={block.container_css}
    />
  );
};
