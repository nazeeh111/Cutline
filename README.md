# Cutline

Build an editable first cut from a structured brief. Revise a beat, trim a take or correct a caption locally. Cutline shows which intervals would change and stops the transaction if it would touch a protected edit.

**0.1.0 · local preview** · [Films and editable projects](https://github.com/nazeeh111/Cutline/releases/tag/v0.1.0) · [Comparison](docs/comparison.md)

Use Python 3.11 or later and FFmpeg with ffprobe, libx264 and drawtext on PATH. Inside a virtual environment, run `python -m pip install .`. Unzip a sample project and open a terminal in the folder containing its media.

```sh
cutline studio edit.cut.json
```

Open the printed local URL. Select a caption to seek, preview a trim, then apply or cancel. Locks cover the selected beat. Undo persists in the local project directory.

```sh
cutline compile brief.json fresh.cut.json
cutline inspect fresh.cut.json
cutline export fresh.cut.json fresh.otio
cutline render fresh.cut.json review.mp4
cutline verify fresh.cut.json review.mp4
```

The compiler uses supplied timecoded speech and local audiovisual measurements. It does not transcribe, synthesize speech or contact a provider. This is a short-form, constant-frame-rate workflow. Keep media in the project directory and retain the export base for three-way reconciliation.

Code is MIT licensed. Each sample project carries its own footage credits.
