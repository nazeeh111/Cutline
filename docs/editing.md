# Local editing

A project is a JSON timeline next to its media. Each source has a project-relative path, SHA-256, native clock, decoded length and conformed frame or sample count. Cutline verifies media before saving edits or rendering. Use a separate directory for each production. Keep the source files and the hidden `.cutline` folder for local history and proxies. Only open projects and media you trust.

## Write a brief

A beat gives a story position a stable ID. Specify the intended order and usable ranges. Use integer frames at the project rate, including for candidate in-points. Durations exclude the out-point. This example can run beside the source in the lesson handoff.

```json
{
  "title": "Find the clap",
  "rate": "25/1",
  "sources": {"desk": "lesson.mp4"},
  "transcripts": {
    "desk": [{"in": 0, "length": 137, "text": "Two recorders can start at different times. Look for the clap on both tracks."}]
  },
  "beats": [
    {"id": "start", "find": "Look for the clap", "graphic": "Sound sync"},
    {"id": "measure", "takes": [{"source": "desk", "in": 149, "length": 182}], "protect": ["demonstration"]}
  ]
}
```

* **Takes.** Supply multiple `takes` or use case-insensitive `find` to collect matching transcript cues. No match stops compilation. Each take carries its own `text` or list of `cues` with relative `start`, `length` and `text`. A take can be silent. Local ranking uses luma, edge detail, motion, RMS and clipping. The first candidate wins a tie. Inspect `decisions` for original selection evidence. The live `clips` and inspection mapping are authoritative after manual edits.
* **Coverage.** A beat's optional `broll` contains candidate picture ranges in the same format. The compiler scores detail and motion, skips low-detail coverage and protected beats, then uses head and tail energy to put coverage over up to one third of the continuous dialogue. It picks a small center crop on low-motion shots with quiet edges. Verify the composition visually.
* **Recorder.** Set `audio` to another source alias and `audio_in` to its starting sample at 48 kHz. Omit the offset to correlate scratch audio against the external recorder. Set `audio` to null for picture only. A fixed lag needs matching material at two separated anchors. Repetitions, drifting clocks, missing scratch audio and short recordings can require manual alignment.
* **Beds.** Top-level `music` and `ambience` objects take `source`, optional sample `in`, linear `gain` and optional `protect`. Provide enough material for the whole sequence. A ripple shortens the end of a continuous bed. Mix levels are additive. Check for peaks before delivery.
* **Clock.** The first camera sets the default raster. Use even `width` and `height` for another canvas. Fractions such as `30000/1001` stay rational. Each record boundary independently rounds to the nearest 48 kHz sample, ties to even. A clip owns the difference of its endpoint counts. The UI uses nominal non-drop labels. Conform staggered streams and variable-rate media before import. Source frame positions in the map are rational coordinates before FFmpeg frame-rate conversion.

## Preview, apply, undo

Run these in the lesson directory. Without `--apply` the CLI only previews. Exit 2 signals a conflict or invalid request. A trim removes the requested number of frames from both ends of the linked group, crops its captions and moves later groups. The retained trim is then locked. Partial speech trims require a caption review.

```sh
cutline edit edit.cut.json '{"op":"trim","id":"step4.picture","tail":2}'
cutline edit edit.cut.json '{"op":"trim","id":"step4.picture","tail":2}' --apply
cutline undo edit.cut.json --apply
cutline proxy edit.cut.json
cutline render edit.cut.json master.mov
```

Use `@operation.json` in place of inline JSON in any shell. The same operations are available from Python.

```python
from pathlib import Path
from cutline import compile_brief, revise, render
from cutline.project import Project, read

root = Path("lesson")
p = compile_brief(read(root / "brief.json"), root)
proposal = revise(p, {"op":"grade", "id":"step4.picture", "grade":0.025}, root)
if not proposal["conflicts"]:
    render(proposal["project"], root, root / "look.mp4")
saved = Project(root / "edit.cut.json")
print(saved.edit({"op":"remove", "id":"step1.picture"})["conflicts"])
```

| Operation | Other fields | Effect |
| --- | --- | --- |
| `revise` | `id`, `beat` with explicit takes | Score only that beat. It must keep the same duration. |
| `trim`, `remove` | `id`, optional `head` and `tail` for trim | Preview the affected groups and locks. |
| `grade` | picture `id`, `grade` from −0.3 to 0.3 | Set brightness and protect the manual grade. |
| `lock`, `unlock` | clip `id` | Add a manual lock or explicitly clear **all** locks on the group. Unlock is a separate undoable action. |
| `correct` | caption `id`, supplied `text`, optional absolute `start` and `length` | Change only the caption within the linked beat. |
| `realign` | caption `id`, corrected `lines` array | Divide the existing interval at nearby low-energy points using word counts as an estimate. Verify these approximate boundaries. |
| `replace` | `source` alias and new relative `path` | Match the old and new audio at two anchors within ±30 seconds, retain timeline timing and change source offsets. Keep the old file intact. A picture lag must fit a whole frame within two samples. |

For scripting, pass `revision` to guard against stale commands. `Project.edit(op, apply=True)` saves atomically. No lock has an implicit override. To change protected material, inspect the conflict, unlock the group separately, edit and re-lock it. Corrected captions do not modify recorded audio or certify what was spoken.

MP4 uses H.264 and AAC at the project raster. MOV uses ProRes 422 HQ and 24-bit PCM. Both read the original files. Conversion to project rate, stereo, 48 kHz and the output pixel format still applies. This is an SDR workflow. HDR, variable playback speed and bit-exact passthrough are outside the preview.
