# Conform comparison

[Run the experiment](../scripts/compare.py) to see what survives a replacement, a ripple trim and an incompatible outside edit. This is a synthetic timing test. Its results cannot establish comparable editorial quality, reduced human repair time or performance on the example films.

## Observed results

One completed pass per workflow on the same 640 × 360 fixture, with Python 3.12.16, OpenTimelineIO 0.18.1, NumPy 2.5.5 and FFmpeg 9.1 on Apple silicon. The Cutline pass was rerun on those same inputs after a renderer fix.

| Workflow | Wrong frames | Worst video PTS error | Audio lag by shot, samples | Lowest correlation | Wall seconds |
| --- | ---: | ---: | --- | ---: | ---: |
| video-use helper | 0 | 21.328 ms | 0 / 1280 / 2944 | 0.9462 | 154.513 |
| Additional recorder conform | 0 | 0 ms | 0 / 0 / 0 | 0.9462 | +11.201 |
| Native OTIO | 0 | 0 ms | 0 / 0 / 0 | 0.9462 | 37.828 |
| Cutline | 0 | 0 ms | 0 / 0 / 0 | 0.8874 | 125.872 |

All three workflows rejected the one incompatible edit, accepted zero invalid edits, retained the five-frame local trim and kept A's frame sequence. Each reported lag is common to all three probes in that shot. The helper's first output failed the clock and sync gate, reaching 61.33 ms of audio lag in C. Reusing the helper's video stream and rebuilding audio from the EDL fixed it. This is one observed case with separately encoded AAC segments. The test does not isolate a codec or establish a general failure rate.

| Workflow | Setup workarounds | Planned media conversions | Post-import timeline repairs | Extra output repairs |
| --- | ---: | ---: | ---: | ---: |
| video-use | 1 | 4 | 0 | 1 |
| Native OTIO | 0 | 0 | 0 | 0 |
| Cutline | 0 | 0 | 0 | 0 |

Counts describe the scripted workflow with the shared media runtime available. A setup workaround means a change to get the tool ready. The workspace blocked a full video-use checkout, so we worked with the two verified helper files and tested a sparse checkout. Each initial camera and the replacement required a mux with recorder audio for that helper. Those are four planned conversions. Repairs count interventions after import or after a failed output check. The requested trim, replacement and conflict decision each occurred once per workflow and are excluded from repair counts. Cutline reported both protected B clips and the two incompatible ripple positions of C.

Development also required a shared fallback to a preinstalled media runtime when package downloads failed. We fixed an OTIO range setter in the test driver, isolated simultaneous fixture writers, retried one early import before the Cutline API was available, and reran Cutline after FFmpeg rejected a legacy filter option and the sandbox blocked temporary-directory cleanup. These development events are excluded from playback and export timings.

Wall time spans the scripted edit, import and export, including process startup. It excludes fixture creation, setup, coding, failed development passes and verification. The helper upscaled to 1920 × 1080 while the other arms retained 640 × 360. Tool startup, encoders and concurrent machine load varied, so this is unsuitable for a speed ranking. Each script used zero paid provider requests and incurred $0 in direct provider charges. Hardware, energy, coding-agent and participant costs were unmeasured.

## Task

Three 25 fps takes have separate mono 48 kHz recordings. Each video frame carries its own 10-bit address. Each recorder supplies a different seeded signal. The cameras carry inverted, quieter scratch audio so that using the wrong stream will fail the correlation check.

1. Take frames [10, 60) of A, B and C in order. Protect A and keep the recorder tracks.
2. Replace B with a camera file containing seven extra black frames and matching silence at the head. Save this edit as the common base.
3. Trim five frames from the tail of B locally. Ripple C and its sound earlier.
4. Receive a three-frame trim of the same tail from an external branch of the base. Detect the collision and retain the local decision.
5. Render. Expect 145 frames with starts at 0, 50 and 95. Decode every frame and compare its address and presentation timestamp. At three interior points per shot, cross-correlate one frame of recorder samples against decoded audio within four frames of the displayed picture time.

The gate allows zero wrong frame addresses, under 0.001 ms of picture timestamp error, at most one sample of absolute audio offset and a minimum correlation of 0.80. Protected A covers the first 50 frame addresses and first three audio probes. The audio checks sample the interior and do not certify every sample, fades or perceptual quality.

## What each workflow received

The same coding model wrote and operated all three workflows in one session. The requested ranges and conflict policy were fixed. After scripting, all runs use local tools without model calls. This design tests conform mechanics and includes custom code for both references. It has no randomized operator trials, no blinded ratings and no human participants.

- [video-use](https://github.com/browser-use/video-use/tree/43cfc566833548093455c9d4a46bd69913b7e552) used the upstream unmodified `helpers/render.py` with `--fps 25 --no-subtitles --no-loudnorm`, a saved EDL and two branch EDLs. The harness attached each recorder to its camera with FFmpeg, detected the replacement offset from frame IDs, and checked the competing EDL tails against the saved edit. It supplied those safeguards. No transcription or full conversation-driven skill session was exercised.
- **Native OTIO** used linked picture and recorder tracks, a saved and reopened timeline, ID-based replacement alignment, explicit protected metadata, a three-way timing check and a single FFmpeg conform. These are capabilities of the tested script. The OTIO data model alone does not implement this editing policy.
- **Cutline** used its brief compiler, scratch-audio alignment, trim, OTIO export, saved-base reconciliation and renderer. Both OTIO workflows read a separately serialized external timeline with the same paired duration change. An external editor operator was not involved.

## Reproduce

From a Cutline checkout with its dependencies, Git, FFmpeg and ffprobe on PATH, check out only the two needed helper files. A run creates an isolated directory under `.work/compare` with inputs, decisions, rendered files and per-workflow JSON measurements.

```sh
git clone --no-checkout https://github.com/browser-use/video-use.git .work/video-use
git -C .work/video-use sparse-checkout set --no-cone '/helpers/render.py' '/helpers/grade.py'
git -C .work/video-use checkout --detach 43cfc566833548093455c9d4a46bd69913b7e552
python scripts/compare.py
```

The script verifies helper bytes against the pinned Git tree. Use `python scripts/compare.py cutline` or `python scripts/compare.py timeline` to run either arm without a video-use checkout. For the reference helper, a failed timing gate triggers one additional attempt that copies the encoded video, resets the video epoch and conforms the EDL audio in a single pass. The first result remains inspectable.
