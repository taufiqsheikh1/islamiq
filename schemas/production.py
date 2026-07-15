"""schemas/production.py — bridge schema handed to the Remotion render engine.

Image layers and overlay blocks are decoupled independent tracks.
The timeline is constructed from two parallel sequences composited together.
"""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field


Modality = Literal["STATIC_IMAGE", "HTML_ONLY", "HYBRID_HTML"]
TextStyle = Literal["title", "body", "arabic", "translation", "bullet", "step", "left", "right", "stat", "question", "myth", "truth"]
AnimationType = Literal["fadeIn", "slideUp", "slideDown", "scaleIn", "typewriter", "countUp", "strikeThrough", "slideInLeft", "slideInRight"]
TransitionType = Literal["cut", "fade"]
LayoutName = Literal[
    "centered_title",
    "verse_card",
    "bullet_list",
    "cinematic_body",
    "split_panel",
    "minimal_body",
    "step_progression",
    "contrast_split",
    "stat_callout",
    "question_spotlight",
    "myth_bust",
]


class TransitionSpec(BaseModel):
    type: TransitionType = "fade"
    frames: int = 15


class ImageLayer(BaseModel):
    """One image on the timeline. Independent of overlays."""
    id: int
    start_frame: int
    duration_frames: int
    start_sec: float
    end_sec: float
    concept: str
    path: str | None = None
    transition_in: TransitionSpec = Field(default_factory=TransitionSpec)
    transition_out: TransitionSpec = Field(default_factory=TransitionSpec)


class MotionText(BaseModel):
    text: str
    style: TextStyle = "body"
    delay_frames: int = 0


class Animation(BaseModel):
    target_index: int = 0
    type: AnimationType = "fadeIn"
    start_frame_from_scene_start: int = 0
    duration_frames: int = 30
    from_y: int | None = None
    to_y: int | None = None


class OverlayBlock(BaseModel):
    """One overlay block on the timeline. Independent of images."""
    id: int
    start_frame: int
    duration_frames: int
    start_sec: float
    end_sec: float
    layout: LayoutName = "minimal_body"
    texts: list[MotionText] = Field(default_factory=list)
    animations: list[Animation] = Field(default_factory=list)
    background_css: str | None = None
    transition_in: TransitionSpec = Field(default_factory=TransitionSpec)
    transition_out: TransitionSpec = Field(default_factory=TransitionSpec)
    style_summary: str = ""
    sentence_start_idx: int | None = None
    sentence_end_idx: int | None = None
    start_offset_sec: float = 0.0
    end_offset_sec: float = 0.0
    item_timing: list[dict] | None = None


class ProductionMeta(BaseModel):
    fps: int
    resolution: dict[str, int]
    audio_path: str
    total_duration_sec: float
    intro_seconds: float = 0.0
    outro_seconds: float = 0.0


class ProductionPlan(BaseModel):
    meta: ProductionMeta
    image_layers: list[ImageLayer] = Field(default_factory=list)
    overlay_blocks: list[OverlayBlock] = Field(default_factory=list)
    director_note: str
