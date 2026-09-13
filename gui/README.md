# islamiq GUI — Audio Fixer

Browser-based tool for surgically correcting TTS audio at the **sentence** level. It lets you regenerate individual sentences, preview alternative takes, and commit the chosen versions into the final audio — without re-running TTS on the whole script.

## Running

```bash
python gui/server.py            # opens http://localhost:8765 in the browser
python gui/server.py --no-browser   # server only
```

Then open `http://localhost:8765`. The root path redirects to `/tools/audio-fixer/`.

Requirements: Python 3.11+, `ffmpeg` on PATH, a configured ElevenLabs API key (for regeneration).

Static files are served with `Cache-Control: no-store`, so a browser refresh always picks up the latest `app.js`/`index.html` — no cache-busting needed.

## Workflow

1. **Open a project** (dropdown, top-left). The script renders as a list of sentence blocks with word-level timestamps.
2. **Edit text** (pencil icon) — optional. Click the regenerate icon on any sentence to have ElevenLabs re-synthesize it.
3. **Preview** — the new take is saved as a version (`v1`, `v2`, …). Use the `< >` nav on a sentence to audition versions as standalone clips. Press **Play** to hear the whole timeline with all pending versions spliced in — the server renders exactly what Apply will produce.
4. **Apply** — the single Apply button commits every pending change: versions are marked applied, then `audio.mp3` + `script.srt` + `sentence_map.json` are rebuilt from the canonical timeline. Pending count is shown in the status bar.

## Concepts

### Versions

Each fixed sentence lives under the project's `_tts_chunks/_versions/`:

```
_tts_chunks/_versions/chunk_001/sent_010/
├── v0.mp3            # original take (extracted from the pristine chunk)
├── v0.json           # original character alignment, timestamps normalized to 0
├── v1.mp3            # regenerated take
├── v1.json
└── manifest.json     # {"versions": [...], "active": "...", "applied": null}
```

- `active` — the version currently selected for preview.
- `applied` — the version that has been committed into the audio.
- A sentence needs committing when `active != applied` (and `active` is not `v0`).

### Chunks are immutable

Chunk audio files (`_tts_chunks/chunk_NNN.mp3`) are **never modified**. Edits live only in the version manifests. The final `audio.mp3` is always *rendered* from pristine chunks + committed version clips + inter-chunk gaps by `core/timeline.py`. This is what makes the timing model safe — see below.

### Playback

The GUI uses a single plain `<audio>` element. When there are pending (un-applied) versions, pressing Play POSTs `/preview`, which renders `preview_audio.mp3` server-side (the same code path as Apply, just with pending versions), and the browser plays that file. With no pending versions it plays `audio.mp3` directly. Preview and Apply therefore can never disagree. Word highlighting is driven by `timeupdate` against the sentence data from `/data`, which is already in final-audio timebase.

## API

Base: `/api/project/<name>/…`

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/projects` | List projects (those with `_tts_chunks/`) |
| GET | `/api/project/<name>/data` | Sentences with absolute word timings, versions, `active`/`applied`, `version_durations` |
| GET | `/api/project/<name>/audio` | `audio.mp3` (HTTP Range supported) |
| GET | `/api/project/<name>/preview-audio` | `preview_audio.mp3` (HTTP Range supported) |
| GET | `/api/project/<name>/version-audio/<chunk>/<sent>/<version>` | Version clip MP3 |
| POST | `/api/project/<name>/fix` | Regenerate a sentence (`{chunk, sentence, new_text?}`) — saves a version, sets it active |
| POST | `/api/project/<name>/select-version` | Set `active` version (`{chunk, sentence, version}`) — preview only |
| POST | `/api/project/<name>/apply` | Commit pending versions for one chunk (`{chunk}`) — manifests only, no rebuild |
| POST | `/api/project/<name>/apply-all` | Commit pending versions across all chunks |
| POST | `/api/project/<name>/rejoin` | Rebuild `audio.mp3` + `script.srt` + `sentence_map.json` from committed versions |
| POST | `/api/project/<name>/preview` | Render `preview_audio.mp3` with pending versions spliced in |
| POST | `/api/project/<name>/remap` | Rebuild `sentence_map.json` from `script.srt` |

The Apply button calls **apply → rejoin** in sequence, then reloads the data.

## Timing model

Sentence and word timestamps come from the canonical timeline (`core/timeline.py`), derived only from **real audio durations** (ffprobe). A regenerated sentence occupies its version clip's real duration; everything after it shifts by that exact real delta. Chunks keep their inter-chunk `gap_ms` (`config.json` → `tts.chunking.gap_ms`, default 250ms). Because timestamps are never computed by arithmetic on character-array spans, regenerating a sentence can never drift downstream timestamps.

## Files

| Path | Role |
|---|---|
| `gui/server.py` | HTTP server + JSON API (`SimpleHTTPRequestHandler`) |
| `gui/tools/audio-fixer/index.html` | Single-page UI (script, player, Apply button) |
| `gui/tools/audio-fixer/app.js` | All logic: data loading, playback, timeline highlighting, preview, Apply flow |
| `gui/tools/audio-fixer/style.css` | Styling |
| `core/timeline.py` | Canonical timeline: render, rebuild, offsets, sentence computation |
| `core/audio_fix.py` | Version storage, regeneration, commit, migration, find/show |
| `core/sentence_map.py` | SRT → `sentence_map.json` (used by rebuild) |
| `pipeline/tts.py` | `rejoin()` — delegates to `timeline.rebuild` |
