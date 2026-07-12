"""schemas/fractal.py — recursive scene tree models.

The fractal tree is the output of Phase 1 (Divide). It recursively partitions
the narration into visually coherent segments.
"""
from __future__ import annotations
from pydantic import BaseModel, Field


class SentenceRange(BaseModel):
    """Inclusive sentence indices and the corresponding time window."""
    start_idx: int
    end_idx: int
    start_sec: float
    end_sec: float


class FractalNode(BaseModel):
    """A node in the recursive scene tree."""
    id: str
    depth: int = 0
    range: SentenceRange
    children: list[FractalNode] = Field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        return not self.children

    @property
    def duration_sec(self) -> float:
        return self.range.end_sec - self.range.start_sec

    def leaves(self) -> list[FractalNode]:
        """Return all leaf nodes under this node, in chronological order."""
        if self.is_leaf:
            return [self]
        result: list[FractalNode] = []
        for child in self.children:
            result.extend(child.leaves())
        return result


class FractalTree(BaseModel):
    """Root of the recursive scene tree."""
    root: FractalNode
    director_note: str

    def leaves(self) -> list[FractalNode]:
        return self.root.leaves()
