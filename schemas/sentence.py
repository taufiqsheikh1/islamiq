"""schemas/sentence.py — sentence map models.

The sentence map is the first structured artifact produced from script.srt.
It preserves the spoken text as sentences with accurate timestamps derived
from the word-level (or segment-level) SRT data.
"""
from __future__ import annotations
from pydantic import BaseModel


class WordEntry(BaseModel):
    """A single spoken word with its start/end time in seconds."""
    text: str
    start_sec: float
    end_sec: float


class SentenceEntry(BaseModel):
    """A sentence delimited by Bengali/Universal sentence enders."""
    index: int
    text: str
    words: list[WordEntry]
    start_sec: float
    end_sec: float


class SentenceMap(BaseModel):
    """Ordered list of sentences covering the entire narration."""
    sentences: list[SentenceEntry]

    @property
    def duration_sec(self) -> float:
        if not self.sentences:
            return 0.0
        return self.sentences[-1].end_sec

    def text_for_range(self, start_idx: int, end_idx: int) -> str:
        """Concatenate sentences in the inclusive range [start_idx, end_idx]."""
        return " ".join(s.text for s in self.sentences[start_idx : end_idx + 1])

    def time_for_range(self, start_idx: int, end_idx: int) -> tuple[float, float]:
        """Return (start_sec, end_sec) for the inclusive sentence range."""
        return (
            self.sentences[start_idx].start_sec,
            self.sentences[end_idx].end_sec,
        )
