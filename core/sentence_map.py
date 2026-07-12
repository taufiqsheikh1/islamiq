"""core/sentence_map.py — convert script.srt into sentence_map.json.

The sentence map splits every SRT segment into sentences using Bengali/Universal
sentence enders and distributes timestamps proportionally across words so each
sentence (and each word inside it) gets a stable start/end time.
"""
from __future__ import annotations
import json
from pathlib import Path

from core import srt as srt_module
from schemas.sentence import SentenceMap, SentenceEntry, WordEntry


# Sentence-ending punctuation used in Bengali and spoken narration.
SENTENCE_ENDERS = ("।", "?", "!", "॥")


def _ends_sentence(token: str) -> bool:
    """Return True if the token ends with a sentence delimiter."""
    return any(token.endswith(d) for d in SENTENCE_ENDERS)


def _split_into_sentences(text: str) -> list[str]:
    """Split a segment's text into individual sentences by sentence enders."""
    text = text.strip()
    if not text:
        return []

    tokens = text.split()
    sentences: list[str] = []
    buffer: list[str] = []

    for token in tokens:
        buffer.append(token)
        if _ends_sentence(token):
            sentences.append(" ".join(buffer).strip())
            buffer = []

    if buffer:
        # Trailing fragment without a sentence ender becomes its own sentence.
        sentences.append(" ".join(buffer).strip())

    return sentences


def _distribute_words(sentence_text: str, seg_start: float, seg_end: float,
                      seg_words: list[str], used_word_count: int,
                      total_seg_words: int) -> tuple[list[WordEntry], int]:
    """
    Distribute a slice of `seg_words` across `sentence_text` proportionally.

    Returns the WordEntry list for this sentence and the number of words used.
    """
    words_in_sentence = sentence_text.split()
    n = len(words_in_sentence)
    if n == 0:
        return [], used_word_count

    seg_duration = seg_end - seg_start
    if total_seg_words == 0 or seg_duration <= 0:
        # Degenerate: give the whole segment duration to the sentence.
        step = seg_duration / n if n else 0.0
        entries = []
        for i, w in enumerate(words_in_sentence):
            w_start = seg_start + i * step
            w_end = seg_start + (i + 1) * step
            entries.append(WordEntry(text=w, start_sec=round(w_start, 3),
                                      end_sec=round(w_end, 3)))
        return entries, used_word_count + n

    # Proportional slice of the segment's time window.
    start_word_idx = used_word_count
    end_word_idx = used_word_count + n
    ratio_start = start_word_idx / total_seg_words
    ratio_end = end_word_idx / total_seg_words

    sent_start = seg_start + ratio_start * seg_duration
    sent_end = seg_start + ratio_end * seg_duration
    step = (sent_end - sent_start) / n

    entries = []
    for i, w in enumerate(words_in_sentence):
        w_start = sent_start + i * step
        w_end = sent_start + (i + 1) * step
        entries.append(WordEntry(text=w, start_sec=round(w_start, 3),
                                  end_sec=round(w_end, 3)))
    return entries, used_word_count + n


def build(srt_path: str | Path) -> SentenceMap:
    """Build a SentenceMap from an SRT file."""
    segments = srt_module.parse(srt_path)
    sentences: list[SentenceEntry] = []
    global_index = 0

    for seg in segments:
        seg_text = seg["text"].strip()
        seg_start = seg["start"]
        seg_end = seg["end"]
        seg_words = seg_text.split()
        total_seg_words = len(seg_words)

        sentence_texts = _split_into_sentences(seg_text)
        if not sentence_texts:
            # Fallback: treat the whole segment as one sentence.
            sentence_texts = [seg_text]

        used_word_count = 0
        for stext in sentence_texts:
            word_entries, used_word_count = _distribute_words(
                stext, seg_start, seg_end, seg_words, used_word_count,
                total_seg_words
            )
            start_sec = word_entries[0].start_sec if word_entries else seg_start
            end_sec = word_entries[-1].end_sec if word_entries else seg_end
            sentences.append(SentenceEntry(
                index=global_index,
                text=stext,
                words=word_entries,
                start_sec=round(start_sec, 3),
                end_sec=round(end_sec, 3),
            ))
            global_index += 1

    return SentenceMap(sentences=sentences)


def build_and_save(srt_path: str | Path, out_path: str | Path) -> SentenceMap:
    """Build the map and write it to disk as JSON."""
    sm = build(srt_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(sm.model_dump(), indent=2, ensure_ascii=False),
                        encoding="utf-8")
    return sm


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python -m core.sentence_map <script.srt> <sentence_map.json>")
        sys.exit(1)
    sm = build_and_save(sys.argv[1], sys.argv[2])
    print(f"Wrote {len(sm.sentences)} sentences -> {sys.argv[2]}")
