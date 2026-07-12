export interface MotionText {
  text: string;
  style: "title" | "body" | "arabic" | "translation" | "bullet";
  delay_frames: number;
}

export interface Animation {
  target_index: number;
  type: "fadeIn" | "slideUp" | "slideDown" | "scaleIn" | "typewriter";
  start_frame_from_scene_start: number;
  duration_frames: number;
  from_y?: number;
  to_y?: number;
}

export interface MotionBlueprint {
  template: "KineticText" | "StaticScene" | "HtmlOnly";
  texts: MotionText[];
  animations: Animation[];
  background_css?: string | null;
  style_summary?: string;
}

export interface SceneEntry {
  id: number;
  modality: "STATIC_IMAGE" | "HTML_ONLY" | "HYBRID_HTML";
  start_sec: number;
  end_sec: number;
  start_frame: number;
  duration_frames: number;
  base_image?: string | null;
  image_concept?: string | null;
  motion?: MotionBlueprint | null;
}

export interface ProductionMeta {
  fps: number;
  resolution: { width: number; height: number };
  audio_path: string;
  total_duration_sec: number;
}

export interface ProductionPlan {
  meta: ProductionMeta;
  scenes: SceneEntry[];
  director_note: string;
}

export interface RenderProps {
  plan?: ProductionPlan;
}
