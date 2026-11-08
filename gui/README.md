# islamiq GUI — Audio Fixer

Browser-based tool for surgically correcting TTS audio at the **sentence** level. It lets you regenerate individual sentences, preview alternative takes, and bake the chosen versions into the final audio — without re-running TTS on the whole script.

## Running

```bash
python gui/server.py            # opens http://localhost:8765 in the browser
python gui/server.py --no-browser   # server only
```

Or launch it in an external terminal (same as the pipeline does):

```powershell
powershell -File scripts/launch_audiofixer.ps1
```

Then open `http://localhost:8765`. The root path redirects to `/tools/audio-fixer/`.

Requirements: Python 3.11+, `ffmpeg` on PATH, a configured ElevenLabs API key (for regeneration).

Static files are served with `Cache-Control: no-store`, so a browser refresh always picks up the latest `app.js`/`index.html` — no cache-busting needed.

## Workflow

1. **Open a project** (dropdown, top-left). The script renders as a list of sentence blocks with word-level timestamps.
2. **Edit text** (pencil icon) — optional. Click the regenerate icon on any sentence to have ElevenLabs re-synthesize it.
3. **Preview** — the new take is saved as a version (`v1`, `v2`, …). Use the `< >` nav on a sentence to cycle versions and hear them. Word highlight follows the version clip's own timing.
4. **Apply** — the single Apply button commits every pending (active-but-not-applied) change: it splices the versions into their chunks, rejoins all chunks into `audio.mp3`, and rebuilds `script.srt` + `sentence_map.json`. Pending count is shown in the status bar.

## Concepts

### Versions

Each fixed sentence lives under the project's `_tts_chunks/_versions/`:

```
_tts_chunks/_versions/chunk_001/sent_010/
├── v0.mp3            # original take (extracted from the chunk)
├── v0.json           # original character alignment, timestamps normalized to 0
├── v1.mp3            # regenerated take
├── v1.json
└── manifest.json     # {"versions": [...], "active": "...", "applied": null}
```

- `active` — the version currently selected for preview/playback.
- `applied` — the version that has been spliced into the chunk.
- A sentence needs committing when `active != applied` (and `active` is not `v0`).

Version durations and word timings are read from each version's alignment JSON and exposed to the GUI as `version_durations` / `version_words`.

### Playback engine (`app.js`)

The GUI does **not** re-render audio to disk on preview. Instead it:

1. Decodes `audio.mp3` plus the active version clips once.
2. Stitches them into a single in-memory `AudioBuffer` and plays it with one `AudioBufferSourceNode`.
3. Each swapped sentence's version clip **replaces its entire slot** (from its start to the next sentence's start). When the clip ends, main audio resumes exactly at the slot's end — no gaps, no duplicated tails, no overlap.
4. The whole buffer is cached and rebuilt only when the set of active versions changes.

This keeps preview instant and makes the virtual timeline consistent for seeking, word highlighting, and the progress bar. If Web Audio is unavailable or decoding fails, playback falls back to a plain `<audio>` element.

## API

Base: `/api/project/<name>/…`

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/projects` | List projects (those with `_tts_chunks/`) |
| GET | `/api/project/<name>/data` | Sentences with word timings, versions, `active`/`applied`, `version_durations`, `version_words` |
| GET | `/api/project/<name>/audio` | `audio.mp3` (HTTP Range supported) |
| GET | `/api/project/<name>/version-audio/<chunk>/<sent>/<version>` | Version clip MP3 |
| POST | `/api/project/<name>/fix` | Regenerate a sentence (`{chunk, sentence, new_text?}`) |
| POST | `/api/project/<name>/select-version` | Set `active` version (`{chunk, sentence, version}`) — preview only |
| POST | `/api/project/<name>/apply` | Splice all pending versions into a chunk (`{chunk}`) |
| POST | `/api/project/<name>/rejoin` | Concatenate chunk MP3s → `audio.mp3`, rebuild `script.srt` |
| POST | `/api/project/<name>/remap` | Rebuild `sentence_map.json` from `script.srt` |

The Apply button calls **apply → rejoin → remap** in sequence, then reloads the data.

## Timing model

Sentence timestamps are chunk-local in `chunk_*.json`. The GUI maps them to the whole-file timeline using `_chunk_global_offsets()`: each chunk's offset is the cumulative sum of previous chunks' durations plus the configured inter-chunk `gap_ms` (`config.json` → `tts.chunking.gap_ms`, default 250ms).

## Files

| Path | Role |
|---|---|
| `gui/server.py` | HTTP server + JSON API (`SimpleHTTPRequestHandler`) |
| `gui/tools/audio-fixer/index.html` | Single-page UI (script, player, Apply button) |
| `gui/tools/audio-fixer/app.js` | All logic: data loading, Web Audio engine, timeline, highlighting, Apply flow |
| `gui/tools/audio-fixer/style.css` | Styling |
| `core/audio_fix.py` | Version storage, extraction, splicing, regeneration, offsets |
| `core/sentence_map.py` | SRT → `sentence_map.json` (used by remap) |
| `pipeline/tts.py` | `rejoin()` — chunk concatenation + SRT rebuild |
