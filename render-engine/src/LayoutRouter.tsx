import React from "react";
import type { OverlayBlock, ItemTiming } from "./types";
import { CenteredTitle } from "./layouts/CenteredTitle";
import { VerseCard } from "./layouts/VerseCard";
import { BulletList } from "./layouts/BulletList";
import { CinematicBody } from "./layouts/CinematicBody";
import { SplitPanel } from "./layouts/SplitPanel";
import { MinimalBody } from "./layouts/MinimalBody";
import { StepProgression } from "./layouts/StepProgression";
import { ContrastSplit } from "./layouts/ContrastSplit";
import { StatCallout } from "./layouts/StatCallout";
import { QuestionSpotlight } from "./layouts/QuestionSpotlight";
import { MythBust } from "./layouts/MythBust";

interface LayoutProps {
  texts: OverlayBlock["texts"];
  animations: OverlayBlock["animations"];
  background_css?: string | null;
  item_timing?: ItemTiming[] | null;
}

const LAYOUT_MAP: Record<string, React.FC<LayoutProps>> = {
  centered_title: CenteredTitle,
  verse_card: VerseCard,
  bullet_list: BulletList,
  cinematic_body: CinematicBody,
  split_panel: SplitPanel,
  minimal_body: MinimalBody,
  step_progression: StepProgression,
  contrast_split: ContrastSplit,
  stat_callout: StatCallout,
  question_spotlight: QuestionSpotlight,
  myth_bust: MythBust,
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
          item_timing={block.item_timing}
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
    />
  );
};
