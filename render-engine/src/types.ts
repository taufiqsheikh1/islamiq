export interface MotionText {
  text: string;
  style?: "arabic" | "translation" | null;
  delay_frames: number;
  css?: string | null;
}

export interface Animation {
  target_index: number;
  type: "fadeIn" | "slideUp" | "slideDown" | "scaleIn" | "typewriter" | "countUp" | "strikeThrough" | "slideInLeft" | "slideInRight";
  start_frame_from_scene_start: number;
  duration_frames: number;
  from_y?: number | null;
  to_y?: number | null;
}

export interface TransitionSpec {
  type: "cut" | "fade";
  frames: number;
}

export interface ImageLayer {
  id: number;
  start_frame: number;
  duration_frames: number;
  start_sec: number;
  end_sec: number;
  concept: string;
  path?: string | null;
  transition_in: TransitionSpec;
  transition_out: TransitionSpec;
}

export type LayoutName = "verse_card" | "dynamic";

export interface OverlayBlock {
  id: number;
  start_frame: number;
  duration_frames: number;
  start_sec: number;
  end_sec: number;
  layout: LayoutName;
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
  container_css?: string | null;
  transition_in: TransitionSpec;
  transition_out: TransitionSpec;
  style_summary: string;
  sentence_start_idx?: number | null;
  sentence_end_idx?: number | null;
  start_offset_sec?: number;
  end_offset_sec?: number;
  item_timing?: ItemTiming[] | null;
}

export interface ItemTiming {
  text_index: number;
  start_frame: number;
}

export interface ProductionMeta {
  fps: number;
  resolution: { width: number; height: number };
  audio_path: string;
  total_duration_sec: number;
  intro_seconds: number;
  outro_seconds: number;
}

export interface ProductionPlan {
  meta: ProductionMeta;
  image_layers: ImageLayer[];
  overlay_blocks: OverlayBlock[];
  director_note: string;
}

export interface RenderProps {
  plan?: ProductionPlan;
}
