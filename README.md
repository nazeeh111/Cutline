# Cutline

Turn a shot list or timecoded transcript into an editable first cut. Select a beat to try a different take, correct its captions or preview a ripple trim. A protected quote, demonstration, reaction, manual trim or grade stops an incompatible change before it reaches disk.

**0.1.0 · local preview** · [Get the compiler and sample projects](https://github.com/nazeeh111/Cutline/releases/tag/v0.1.0) · [Editing guide](docs/editing.md) · [Editor exchange](docs/interchange.md) · [Measured comparison](docs/comparison.md)

![Seven frames late, a sync lesson edited in Cutline. The camera and recorder peaks are seven frames apart.](docs/seven-frames.png)

*Seven frames late* · Cutline contributors · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Frame from the instructional export.

## Try an edit

Use Python 3.12 and FFmpeg with ffprobe, libx264 and drawtext on PATH. The studio and compiler use the same local engine. No account or online model is required.

1. Download the wheel and the installer for your system from the [release](https://github.com/nazeeh111/Cutline/releases/tag/v0.1.0). Keep both files together. Run `sh install.sh` on macOS or Linux, or `./install.ps1` in PowerShell on Windows. These scripts create a virtual environment and resolve Python dependencies. You can also run `python -m pip install .` from a source checkout in an activated environment.
2. Unzip **lesson-editable.zip**. The project folder contains a structured brief, the actual source video, an edit and its external returns. Run the installed command from that folder. The installers print its full path.
3. Select the first transcript line and preview a tail trim. It would move the locked third beat. Cancel the preview, trim the final beat instead, then undo. The first preview encodes a local proxy.

```sh
cutline studio edit.cut.json
```

Open the printed loopback URL. To work entirely from the terminal, start in the same folder.

```sh
cutline compile brief.json fresh.cut.json
cutline inspect fresh.cut.json
cutline export fresh.cut.json fresh.otio
cutline render fresh.cut.json review.mp4
cutline verify fresh.cut.json review.mp4
```

## Inspect the two films

| Film | Editable material | Checks on the shipped MP4 |
| --- | --- | --- |
| [Seven frames late](https://github.com/nazeeh111/Cutline/releases/download/v0.1.0/lesson.mp4) | [Original instructional animation with scripted narration](https://github.com/nazeeh111/Cutline/releases/download/v0.1.0/lesson-editable.zip) | [574 frames, 135 protected, 12 sync anchors](docs/checks/lesson.json) |
| [The Bridge](https://github.com/nazeeh111/Cutline/releases/download/v0.1.0/conversation.mp4) | [Dialogue and reactions with four separate WAVs derived from camera soundtracks](https://github.com/nazeeh111/Cutline/releases/download/v0.1.0/conversation-editable.zip) | [634 frames, 320 protected, 27 sync anchors](docs/checks/conversation.json) |

Both handoffs include OTIO, a saved base, editable MLT and Auto-Editor projects, independent returns and a rejected outside trim. The [verification guide](docs/verification.md) describes the headless reopen, tested limits and reproduction commands. Native timelines carry picture and sound cuts. Render from Cutline to include generated text, framing, grades and the final mix.

## What the preview can decide

A brief supplies ordered beats, candidate source intervals and approved text. Cutline scores frames and audio, selects among takes, can place a J or L cut over supplied B-roll, and sets conservative framing and sound envelopes. The transcript is supplied by the editor. The compiler never generates speech. A revision can re-evaluate one beat while retaining the surrounding edit. Proxies and final movies currently re-encode the composition.

This release targets short constant-rate projects with trusted local media. It does not interpret arbitrary prose, understand the meaning of footage, perform automatic speech recognition or replace a full nonlinear editor. The [scripted comparison](docs/comparison.md) measures timing failures on one fixture. Editorial parity and human time savings remain untested.

## Source and rights

Run `python -m unittest discover -s tests -v` with the media dependencies installed. Report a problem with a minimal brief, tool versions and anonymized timing data. Keep private footage and project history out of issues.

Code is [MIT licensed](LICENSE). *The Bridge* uses [Tears of Steel (CC) Blender Foundation](https://mango.blender.org/) under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Music by Joram Letwory. [Supercut](https://github.com/pungme/supercut-sample-footage/releases/tag/sample-footage-v1) trimmed and encoded the camera clips. This edit reassembles excerpts, separates audio, changes timing and framing, mixes levels and adds text. Each handoff includes credits and its media license.
