# How to make rabbi1.2 overlays sync perfectly

Written 2026-08-03. This is the concrete, step-by-step recipe for re-anchoring
every overlay in the rabbi1.2 design to the *actual* v1 audio, on the
`feat/audio-canonical-timeline` branch.

See `docs/audio-caption-sync-comparison.md` for the background: the desync was
caused by planning overlays against the stale v0 `sentence_map.json` while the
audio contained v1 clips whose per-sentence durations differ from the v0 spans.

---

## Why a plain re-sync isn't enough

The design was compiled against the **v0** sentence_map. The applied audio uses
27 v1 clips. `plan_tools sync` only re-anchors overlays to the map it is given —
if the map is still v0, the overlays stay wrong. The map must first be rebuilt
from the *measured* v1 audio, then the design re-synced to that new map.

So the recipe is: **rejoin (rebuild map) → sync → stage → review → render.**

---

## Prerequisites

- On the `feat/audio-canonical-timeline` branch.
- The 27 v1+ versions are applied for the project (committed state in the
  version manifests). If not, apply them first with the audio-fixer GUI
  (Select → Apply).
- `projects/rabbi1.2/_tts_chunks/` intact (pristine chunks are immutable; edits
  live only in the manifests).

---

## Steps

### 1. Rebuild audio + captions from the real v1 audio

```bash
python run.py rejoin --project rabbi1.2
```

This renders `audio.mp3` from pristine chunks + applied version clips, then
rebuilds `script.srt` **and** `sentence_map.json` from the *measured* durations
of that render (same code path as Apply). No TTS calls, no chunk mutation.

Verify the rebuild produced the v1-based map:

```bash
python -c "
import json, sys
sm = json.load(open('projects/rabbi1.2/sentence_map.json'))
print('sentences:', len(sm['sentences']))
print('last end_sec:', sm['sentences'][-1]['end_sec'])
"
```

The last `end_sec` should be close to the measured `audio.mp3` duration minus
the final chunk's trailing silence — and replaced sentences' boundaries should
reflect v1 word positions, not v0 spans.

### 2. Re-anchor the design to the new map

```bash
python -m core.plan_tools rabbi1.2 sync
python -m core.plan_tools rabbi1.2 stage
```

`sync` re-anchors every overlay block to the v1-based sentence boundaries
(keeping your image↔sentence mapping intact); `stage` publishes the updated
assets/plan for Remotion.

### 3. Review in Remotion Studio

```bash
cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json
```

Play through each replaced sentence: the caption/overlay should now appear and
disappear exactly with the v1 speech — no early cut-ins, no lingering through
the next sentence's start.

### 4. Render

```bash
python run.py render --project rabbi1.2
```

---

## Why this works

- **Chunk trailing silence** is absorbed by chunk boundaries computed from
  **measured** rendered durations (`chunk_start_offsets`), so every chunk
  starts where the audio really starts.
- **v1 clip trailing silence** is accounted for when placing subsequent
  sentences: `local_shift += ver_dur − span` uses the clip's real ffprobe
  duration, so the sentences after a replaced one land exactly on their audio.
- **Rebuild order matters**: audio is rendered *first*, then every timestamp is
  derived from that rendered file — the SRT/map can never disagree with the
  audio.

---

## Traps / notes

- **Never plan or sync against the pre-rejoin map.** If you run `sync` without
  a fresh `rejoin` first, the overlays anchor to v0 timestamps again.
- **Don't re-run `tts`** — it would regenerate v0 audio and wipe the applied
  v1 state.
- **Apply any further version fixes *before* rejoin**, then re-run steps 1–3.
- On `main` this recipe does **not** work: its `rejoin` rebuilds only audio +
  SRT and never refreshes `sentence_map.json`. Use the feat branch.
- Do **not** clip/trim v1 sentences or hand-adjust timestamps — the canonical
  timeline already accounts for trailing silence via measured durations.
