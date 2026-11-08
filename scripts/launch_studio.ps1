# launch_studio.ps1 — open Remotion Studio preview in an external terminal
#
# Usage:  powershell -File scripts/launch_studio.ps1 [-Port 3000]
#
# Spawns `npx remotion studio src/Root.tsx --props=public/props.json` in
# render-engine/ inside its own terminal window so the user can review the
# timeline (Step 2 gate). The staged props.json/images/audio are produced by:
#   python run.py preview --project <name> --no-studio
#   python -m core.plan_tools <name> stage
#
# NOTE: Remotion persists player zoom / preview size in browser localStorage
# keyed per origin. If a stale (tiny) zoom leaks across projects, launch on a
# different -Port to get a clean localStorage origin.

param([int]$Port = 3000)

$root = Split-Path -Parent $PSScriptRoot
$renderEngine = Join-Path $root "render-engine"

Start-Process powershell -ArgumentList '-NoExit', '-Command',
    "npx remotion studio src/Root.tsx --props=public/props.json --port=$Port" -WorkingDirectory $renderEngine

Write-Output "Remotion Studio opened in a new terminal window on http://localhost:$Port"
