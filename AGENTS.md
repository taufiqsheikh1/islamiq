# AGENTS.md — islamiq

AI-directed video production pipeline for Bengali Islamic educational content (Quran-only perspective).

**OpenCode is the AI Director.** All cognitive decisions — planning, reviewing, iterating — are handled by OpenCode. Python scripts handle execution only (TTS, compilation, rendering, image generation).

## Getting started

1. Load the director skill: use the `Skill` tool to load `video-director`
2. Check project state with `ls projects/<name>/`
3. Run `/pipeline <name>` for the full workflow, or use individual steps below

## Pipeline commands

| Command | What it does |
|---|---|
| `/tts <name>` | Generate audio.mp3 + script.srt from script.txt |
| `/sentence-map <name>` | Generate sentence_map.json from SRT |
| `/compile <name>` | Compile design.yaml → production_plan.json |
| `/review <name>` | Analyze plan for layout, timing, content issues |
| `/sync <name>` | Sync timings + normalise paths |
| `/stage <name>` | Copy assets to render-engine/public/ |
| `/preview <name>` | Prepare placeholder preview for Remotion |
| `/images <name>` | Generate real AI images via Pollinations |
| `/render <name>` | Render final video → output.mp4 |
| `/pipeline <name>` | Orchestrate full production |

## Manual view

The Remotion preview requires launching separately:
```
cd render-engine && npx remotion studio src/Root.tsx --props=public/props.json
```

## Project structure

```
projects/<name>/
├── script.txt              # Bengali narration
├── audio.mp3               # TTS audio
├── script.srt              # Word-level subtitles
├── sentence_map.json       # Sentence timestamps
├── design.yaml             # ★ OpenCode writes this during planning
├── production_plan.json    # Compiled Remotion blueprint (auto-generated)
├── assets/                 # AI-generated images
└── output.mp4              # Final render
```

## Key principle

**OpenCode does all cognitive work.** It reads scripts, designs visual plans, reviews output, and iterates. Python scripts are pure executors — they compile, render, and generate. There is no LLM API integration for planning or review.
