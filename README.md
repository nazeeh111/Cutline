## Cutline 0.1.0 · local preview

Compile a timecoded brief, revise one beat, and preview conflicts before a ripple trim. Use the local transcript studio, Python API or CLI. The release targets short, constant-frame-rate projects.

[Start editing](https://github.com/nazeeh111/Cutline/blob/v0.1.0/README.md) · [Interchange](https://github.com/nazeeh111/Cutline/blob/v0.1.0/docs/interchange.md) · [Verification](https://github.com/nazeeh111/Cutline/blob/v0.1.0/docs/verification.md) · [Timing experiment](https://github.com/nazeeh111/Cutline/blob/v0.1.0/docs/comparison.md)

### Install

Download the wheel and the corresponding installer to the same directory. Use Python 3.12, FFmpeg with drawtext and libx264, and ffprobe. Run `sh install.sh` on macOS or Linux or `./install.ps1` in PowerShell. The scripts create a virtual environment. Dependencies can require a download during setup. The Windows installer is unverified. With NumPy and OpenTimelineIO already installed, use `python cutline.pyz --help` directly.

### Open a project

Unzip either editable handoff and run `cutline studio edit.cut.json` inside its folder. Keep downloaded finished films outside the folders containing source media. Each handoff contains media, brief, project, OTIO and saved base, native timelines, independent returns, a lock conflict example, credits and checks. The native timelines carry cuts. Use Cutline to render captions, grades, framing and audio envelopes.

* **Seven frames late** demonstrates a seven-frame recorder offset in 574 frames. Original scripted instructional graphics with CMU Flite narration by Cutline contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
* **The Bridge** is a 634-frame conversation edit with four separate WAV files decoded from the original soundtracks. [Tears of Steel (CC) Blender Foundation](https://mango.blender.org/), music by Joram Letwory, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). [Supercut](https://github.com/pungme/supercut-sample-footage/releases/tag/sample-footage-v1) prepared the camera clips. Cutline reassembled excerpts, separated audio, changed framing, timing and gain, and added titles and captions.

MLT 7.42.0 reopened and re-exported both timelines headlessly. Auto-Editor 31.10.0 rendered both and re-exported the single-source lesson. Its multi-source timeline export requires a license. Shotcut GUI import and interactive browser playback remain unverified. The comparison measures one synthetic conform task. Human repair time and editorial parity were not measured.

Verify downloads against `SHA256SUMS`. Code is MIT licensed. See the media credits above for footage rights.
