# launch_studio.ps1 — open Remotion Studio preview in an external terminal
#
# Usage:  powershell -File scripts/launch_studio.ps1
#
# Spawns `npx remotion studio src/Root.tsx --props=public/props.json` in
# render-engine/ inside its own terminal window so the user can review the
# timeline (Step 2 gate). The staged props.json/images/audio are produced by:
#   python run.py preview --project <name> --no-studio
#   python -m core.plan_tools <name> stage

$root = Split-Path -Parent $PSScriptRoot
$renderEngine = Join-Path $root "render-engine"

Start-Process powershell -ArgumentList '-NoExit', '-Command',
    'npx remotion studio src/Root.tsx --props=public/props.json' -WorkingDirectory $renderEngine

Write-Output "Remotion Studio opened in a new terminal window."