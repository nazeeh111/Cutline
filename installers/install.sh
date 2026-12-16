#!/bin/sh
# Cutline 0.1.0. Run next to the release wheel. No sudo or shell profile edits.
set -eu
src=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
wheel="$src/cutline_studio-0.1.0-py3-none-any.whl"
dest=${1:-"$PWD/cutline-0.1.0"}
[ -f "$wheel" ] || { echo "Put the Cutline 0.1.0 wheel next to this installer." >&2; exit 1; }
[ ! -e "$dest" ] || { echo "Choose an unused install directory." >&2; exit 1; }
for cmd in ffmpeg ffprobe; do
    command -v "$cmd" >/dev/null || { echo "Install $cmd and add it to PATH first." >&2; exit 1; }
done
ffmpeg -hide_banner -filters 2>&1 | grep -q drawtext || { echo "FFmpeg needs drawtext." >&2; exit 1; }
if command -v uv >/dev/null 2>&1; then
    uv venv --python "${CUTLINE_PYTHON:-python3}" "$dest"
    uv pip install --python "$dest/bin/python" "$wheel"
else
    "${CUTLINE_PYTHON:-python3}" -m venv "$dest"
    "$dest/bin/python" -m pip install "$wheel"
fi
"$dest/bin/python" -c 'import numpy, opentimelineio, cutline'
"$dest/bin/cutline" --version
printf 'Open your project with "%s/bin/cutline" studio edit.cut.json\n' "$dest"
