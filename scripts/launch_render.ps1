# launch_render.ps1 — Render SOP: clean temp dirs + launch render in an external terminal
#
# Usage:  powershell -File scripts/launch_render.ps1 -Project <name>
#
# Why an external terminal + TMP redirect?
#   Windows Storage Sense auto-cleans %TEMP% mid-render on low disk, deleting
#   Remotion's working files (e.g. the remotion-audio-mixing dir) and failing the
#   render. This script redirects TMP/TEMP to the repo-local .render-tmp folder
#   (gitignored) which Storage Sense never touches, and runs the render in its
#   own terminal window so it survives independently with live progress.
param(
    [Parameter(Mandatory = $true)]
    [string]$Project
)

$root = Split-Path -Parent $PSScriptRoot
$renderTmp = Join-Path $root ".render-tmp"

# 1. Clean up stale Remotion temp dirs from the OS temp folder
Get-ChildItem "$env:TEMP" -Directory -Filter "remotion-*" -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force

# 2. Ensure the Storage Sense-safe temp dir exists
New-Item -ItemType Directory -Path $renderTmp -Force | Out-Null

# 3. Launch the render in an external terminal with TMP/TEMP redirected
$cmd = '$env:TMP=' + "'$renderTmp'; " +
       '$env:TEMP=' + "'$renderTmp'; " +
       "python run.py render --project $Project"
Start-Process powershell -ArgumentList '-NoExit', '-Command', $cmd -WorkingDirectory $root

Write-Output "Render launched for '$Project' in a new terminal window (TMP -> $renderTmp)."