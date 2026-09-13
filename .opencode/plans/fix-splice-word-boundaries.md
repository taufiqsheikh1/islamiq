# Fix: Preserve word boundaries in audio splice operations

> **SUPERSEDED** — the splicing machinery (`_splice_alignment`, `_splice_word_alignment`, `apply_version`) was removed in the canonical-timeline redesign (`core/timeline.py`). Chunks are now immutable and edits are rendered as an edit list, so word-boundary splicing no longer exists. Keep for history only.

## Root Cause

`_splice_alignment()` in `core/audio_fix.py:826-828` concatenates `pre_chars + new_chars + post_chars` without ensuring whitespace separation at splice boundaries. When ElevenLabs regenerated text lacks leading/trailing spaces that the original alignment had, sentence-ending punctuation (`।`) lands directly adjacent to the next sentence's first character, forming a single word in `characters_to_words()` — which breaks `alignment_to_sentences()` sentence-boundary detection.

## Fix: Insert spaces at splice boundaries when both sides are non-space

### File: `core/audio_fix.py`

#### Change 1: `_splice_alignment()` (line 817 area)

After constructing `new_chars`, `new_starts`, `new_ends` (offset by `pre_duration`), insert:

```python
# Preserve word boundaries: insert space at left splice if both adjacent chars are non-space
if pre_chars and new_chars and not pre_chars[-1].isspace() and not new_chars[0].isspace():
    t = pre_ends[-1]
    new_chars.insert(0, " ")
    new_starts.insert(0, t)
    new_ends.insert(0, t)
```

After constructing `post_chars`, `post_starts`, `post_ends` (offset by `delta`), insert:

```python
# Preserve word boundaries: insert space at right splice if both adjacent chars are non-space
if new_chars and post_chars and not new_chars[-1].isspace() and not post_chars[0].isspace():
    t = new_ends[-1]
    new_chars.append(" ")
    new_starts.append(t)
    new_ends.append(t)
```

#### Change 2: `_splice_word_alignment()` (line 792 area)

Same fix applies here. After constructing `new_chars`/`new_starts`/`new_ends`, insert the left-boundary check. After `post_chars`/`post_starts`/`post_ends`, insert the right-boundary check.

#### Change 3: `apply_version()` (line 321)

This function calls `_splice_alignment()` internally, so Change 1 covers it automatically.

## Verification

After the fix, the chunk will have proper spaces between sentences:

```
Before:    ...দোয়া।সূরা...আটাশ।রাব্বানা...   → 1 merged sentence
After:     ...দোয়া। সূরা...আটাশ। রাব্বানা...  → correct sentence boundaries
```

Test by:
1. `python -c "from core.audio_fix import alignment_to_sentences; import json; a = json.load(open('projects/iman/_tts_chunks/chunk_006.json')); s = alignment_to_sentences(a); print(len(s))"` — should show 7+ sentences, not 4
2. Open GUI → the sentence should appear as a separate block with green regenerated status
