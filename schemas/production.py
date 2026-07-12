"""schemas/production.py — bridge schema handed to the Remotion render engine.

This is the single source of truth for the final video timeline. Python writes
it; Node/Remotion reads it and renders frames.
"""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field


Modality = Literal["STATIC_IMAGE", "HTML_ONLY", "HYBRID_HTML"]
TextStyle = Literal["title", "body", "arabic", "translation", "bullet"]
AnimationType = Literal["fadeIn", "slideUp", "slideDown", "scaleIn", "typewriter"]


class MotionText(BaseModel):
    """A single text element that appears on screen."""
    text: str
    style: TextStyle = "body"
    delay_frames: int = 0


class Animation(BaseModel):
    """A GSAP-style animation applied to a text element or scene layer."""
    target_index: int = 0
    type: AnimationType = "fadeIn"
    start_frame_from_scene_start: int = 0
    duration_frames: int = 30
    from_y: int | None = None
    to_y: int | None = None


class MotionBlueprint(BaseModel):
    """Everything Remotion needs to render the motion layer of one scene."""
    template: Literal["KineticText", "StaticScene", "HtmlOnly"]
    texts: list[MotionText] = Field(default_factory=list)
    animations: list[Animation] = Field(default_factory=list)
    background_css: str | None = None


class SceneEntry(BaseModel):
    """One visual scene on the master timeline."""
    id: int
    modality: Modality
    start_sec: float
    end_sec: float
    start_frame: int
    duration_frames: int
    base_image: str | None = None
    image_concept: str | None = None
    motion: MotionBlueprint | None = None


class ProductionMeta(BaseModel):
    fps: int
    resolution: dict[str, int]
    audio_path: str
    total_duration_sec: float


class ProductionPlan(BaseModel):
    """Complete blueprint for the Remotion renderer."""
    meta: ProductionMeta
    scenes: list[SceneEntry]
    director_note: str
