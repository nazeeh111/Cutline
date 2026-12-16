# Release verification

## Reopen a delivery

Use the release tag, the matching editable ZIP and the rendered MP4. Check `SHA256SUMS` in the download directory. Leave the lesson's output MP4 outside its folder. The source inside the folder has the same filename.

```sh
git clone --branch v0.1.0 https://github.com/nazeeh111/Cutline.git
cd Cutline
python -m pip install .
python -m unittest discover -s tests -v
unzip ../lesson-editable.zip
unzip ../conversation-editable.zip
python scripts/check_handoff.py lesson ../lesson.mp4
python scripts/check_handoff.py conversation ../conversation.mp4
```

The checker opens the project, verifies media hashes, reads the native playlists and compares them with the OTIO export. It reconciles each return against the saved base. It requires the external trim in `conflict.otio` to hit a protected clip without changing local state. The lesson includes a separate valid two-frame tail trim in `outside.otio`. Use [the bridges](interchange.md) to send a new copy through the external tools.

## What was measured

* **Seven frames late** runs 574 frames at 25 fps with 1,102,080 decoded samples. The test checks both sides of every picture cut, the full 135-frame demonstration, 12 sync anchors and the protected dialogue. [Detailed results](checks/lesson.json).
* **The Bridge** runs 634 frames at 24 fps with 1,268,000 decoded samples. The test checks both sides of every picture cut, all 320 frames of protected quotes and reactions, 27 sync anchors and the corresponding protected sound. [Detailed results](checks/conversation.json).
* **External edits** used Auto-Editor 31.10.0 and MLT 7.42.0. The MLT command line independently reserialized both playlists including the separate WAVs. Auto-Editor rendered both and also re-exported the single-source lesson. The conversation's Auto-Editor readback uses the input v3. The MLT return supplies its independent multitrack re-export. The Shotcut and Blender GUIs were not verified.
* **Negative checks** include an incompatible outside trim, delete versus local replacement, missing IDs, changed source hashes and off-grid frame times. A deliberately delayed MOV produced a 24,000-sample clock error. A second MOV with 1.7 seconds of muted audio triggered the interior loss check. These copies are excluded from the release.

The verifier reads presentation timestamps rather than assuming a constant rate from the container. It checks dimensions, decoded frame count, audio timestamps and duration. AAC may have up to 2,048 extra tail samples. Picture identity uses low-resolution center-region luminance with a threshold of 14 levels mean absolute error. For each dialogue clip the verifier checks normalized correlation at up to three high-energy windows with a two-sample lag tolerance and 0.72 minimum correlation. Protected dialogue also gets a contiguous 20 ms window scan with a 0.5 cosine threshold, skipping near-silent material. All measured anchor lags in the two release movies were zero.

These checks can miss visually similar frames, transcription mistakes and changes outside the center. Reframing, mixed beds and creative effects can trigger mismatches. They do not certify content quality, loudness or lip sync by human inspection. Review the result in context before delivery.

## Sources and reproducibility

* [Lesson generator](../examples/lesson.py) takes an output directory, a CMU Flite voice executable and a TrueType font path. The film uses original generated instructional graphics, illustrative waveform data and a prewritten voice track rendered with [Flite](https://github.com/festvox/flite/tree/6c9f20dc915b17f5619340069889db0aa007fcdc). Pillow and Flite are needed only to regenerate this input. The supplied input is ready to edit.
* [Conversation preparation](../examples/conversation.py) takes the [Supercut archive](https://github.com/pungme/supercut-sample-footage/releases/tag/sample-footage-v1) and a destination directory. It checks the publisher's SHA-256, retains four original camera media files and decodes a separate WAV per file. The result is an excerpt edit of a licensed narrative scene. It does not test synchronization of independent production clocks.
* [Comparison methodology and measured costs](comparison.md) cover a shared synthetic replacement task. Raw outputs for [Cutline](checks/cutline.json), [native OTIO](checks/timeline.json), [video-use](checks/video_use.json) and [audio reconform](checks/reconform.json) are available for inspection.
* For an offline wheel build use `uv build --wheel --offline` with uv 0.11.20. The downloadable Python zip application contains the compiler and studio. It uses installed NumPy, OpenTimelineIO, FFmpeg and ffprobe. Installers resolve missing Python packages at setup. The PowerShell path requires independent Windows validation.

The HTTP tests use in-memory requests through the real handler, including media range responses. Interactive browser playback, visual layout and platform installers are separate checks. Local providers are unnecessary. Reproduction can vary with fonts, encoders and media tool versions.
