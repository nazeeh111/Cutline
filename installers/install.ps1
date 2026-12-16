# Cutline 0.1.0. Run next to the release wheel.
param([string]$Destination = (Join-Path (Get-Location) 'cutline-0.1.0'))
$ErrorActionPreference = 'Stop'
$Wheel = Join-Path $PSScriptRoot 'cutline_studio-0.1.0-py3-none-any.whl'
if (!(Test-Path -LiteralPath $Wheel)) { throw 'Place the Cutline 0.1.0 wheel next to this installer.' }
if (Test-Path -LiteralPath $Destination) { throw 'Choose an unused install directory.' }
Get-Command ffmpeg,ffprobe,py | Out-Null
if (!(ffmpeg -hide_banner -filters | Select-String 'drawtext')) { throw 'FFmpeg needs drawtext.' }
py -3 -m venv $Destination
if ($LASTEXITCODE) { throw 'Virtual environment creation failed.' }
$Python = Join-Path $Destination 'Scripts/python.exe'
& $Python -m pip install $Wheel
if ($LASTEXITCODE) { throw 'Installation failed.' }
& $Python -c 'import numpy, opentimelineio, cutline'
if ($LASTEXITCODE) { throw 'Dependency check failed.' }
$Command = Join-Path $Destination 'Scripts/cutline.exe'
& $Command --version
Write-Output "Run & '$Command' studio edit.cut.json from your project."
