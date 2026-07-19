# islamiq GUI

Browser-based tools for managing islamiq video production, primarily the **Audio Fixer** for surgically correcting TTS-generated audio.

## Quick Start

Double-click `start.bat` or run:

```
python gui/server.py
```

Opens at [http://localhost:8765](http://localhost:8765). The launcher page lists all projects with TTS data.

## Audio Fixer

Navigate to a project's audio fixer or go directly to:

```
http://localhost:8765/tools/audio-fixer/?project=<name>
```

### Workflow

1. **Select chunks** — Double-click a sentence to toggle it yellow. Yellow = marked for regeneration.
2. **Edit text** — Right-click a yellow sentence, choose the pencil icon to edit the script text (Enter saves, Esc cancels).
3. **Generate** — Click Generate. Each selected sentence is regenerated via ElevenLabs, surgically spliced into its chunk.
4. **Rejoin + Remap** — After all fixes, click to stitch modified chunks back into `audio.mp3` and rebuild timestamps.
5. **Exit & Clean Up** — Removes backup files created during fix operations and returns to the launcher.

### Undo

Each fixed sentence shows a small undo button (top-right). Click to restore the chunk to its pre-fix state (last-fix undo only — each new fix overwrites the backup).

## Project API

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/projects` | GET | List projects |
| `/api/project/{name}/data` | GET | Sentence structure + fix log |
| `/api/project/{name}/audio` | GET | Full audio (Range support) |
| `/api/project/{name}/fix-log` | GET | Fix log entries |
| `/api/project/{name}/fix` | POST | Full-sentence regeneration |
| `/api/project/{name}/rejoin` | POST | Stitch chunks into audio.mp3 |
| `/api/project/{name}/remap` | POST | Rebuild sentence_map.json |
| `/api/project/{name}/undo` | POST | Restore chunk from backup |
| `/api/project/{name}/cleanup` | POST | Delete backup files |
