# launch_audiofixer.ps1 — open the Audio Fixer GUI in an external terminal
#
# Usage:  powershell -File scripts/launch_audiofixer.ps1
#
# Spawns `python gui/server.py` (http://localhost:8765) inside its own terminal
# window so the user can review/fix TTS audio (Step 1 gate). The server lists all
# projects with _tts_chunks/ — the user picks one from the dropdown.

$root = Split-Path -Parent $PSScriptRoot

Start-Process powershell -ArgumentList '-NoExit', '-Command',
    'python gui/server.py' -WorkingDirectory $root

Write-Output "Audio Fixer GUI opened in a new terminal window."