# Editing outside Cutline

Keep each media file, the project JSON, its exported OTIO and the matching base together. Use a fresh export name for each exchange. The base captures the project that the other editor saw. Continue editing locally while a collaborator works on that export.

```sh
cutline export edit.cut.json review.otio
# After the outside editor returns notes.otio
cutline merge edit.cut.json review.base.json notes.otio
cutline merge edit.cut.json review.base.json notes.otio --apply
```

The first merge checks compatibility and conflicts without writing. A conflict returns exit status 2 and leaves the project untouched. A successful apply enters local undo history. Compare the returned document with the original export before applying. Never replace the base with today's project. The document carries a digest of its saved base.

## Supported OTIO JSON

* One Timeline, one stack, linear tracks, clips with explicit source ranges and interior or leading gaps. Picture, dialogue, ambience, music, graphics and captions use named lanes. Empty lanes are omitted.
* The sequence rate is an exact fraction under `org.cutline`. Standard OTIO time fields also carry a floating point rate. Durations use sequence frames. Picture source positions use the conformed frame rate. Audio source starts use 48,000 Hz samples, including residual offsets smaller than a frame. An off-grid return fails.
* Media references contain project-relative URLs and a SHA-256 digest. Generated text uses a Text generator. Stable clip ID, group, lock reasons and supported style data travel under `org.cutline`. An outside editor must preserve them.
* Existing clips can move within their lane, slip, trim or be removed. Shortening a clip without adding a gap ripples later clips in that lane. An editor can change a graphic's text. Correct speech in Cutline against the recording. Linked tracks do not implicitly follow an outside trim. Inspect them together.
* Unknown JSON metadata on retained timelines, stacks, tracks, clips, gaps before clips and media references survives a merge and re-export. The returned and local metadata dictionaries merge by key against the base. Metadata is distinct from markers, clip display names and application-specific schema objects. Avoid relying on such fields for project state.
* Added clips, relinks, missing IDs, lost tracks, cross-lane moves, nested timelines, disabled items, trailing gaps, transitions and effects fall outside this contract. Unsupported effects raise a warning and block the entire merge. Keep the returned OTIO for inspection.

Timing, source and track identity form a single change per clip. Different local and external timing edits conflict. A local change on another clip survives. A change to a protected clip, including a ripple over it, fails even if the collaborator removed the lock metadata. The current media hashes must still validate before applying. Resolve a disputed change explicitly in Cutline, then export a fresh review copy.

## Shotcut XML and MLT

Use the [MLT](https://github.com/mltframework/mlt/releases/tag/v7.42.0) command-line editor with its core, XML and avformat modules. Run the bridge from the source checkout. Supply `--melt /path/to/melt` if it is outside PATH.

```sh
python scripts/shotcut.py films/review.otio films/mlt-return.otio
cutline merge films/edit.cut.json films/review.base.json films/mlt-return.otio
```

This writes `review.mlt`, a Shotcut-style project with a separate playlist for each picture and sound lane. A new melt process opens it and serializes the complete graph into `mlt-return.mlt`. The bridge reads the returned clip IDs, source URLs, blanks, in-points and inclusive out-points, then builds `mlt-return.otio` against the original export. Use `--trim CLIP_ID 2` to shorten a native clip before the independent reopen, retaining a blank before the next clip. The merge rejects this experiment on locked material. Native testing used MLT 7.42.0 headless. Shotcut GUI import and arbitrary saved Shotcut projects are unverified.

## Auto-Editor

With Auto-Editor on PATH, run the bridge from a source checkout with Cutline's Python environment. Tested against Auto-Editor 31.10.0.

```sh
python scripts/auto_editor.py films/review.otio films/notes.otio
cutline merge films/edit.cut.json films/review.base.json films/notes.otio
```

The bridge creates an editable `review.v3` with picture and audio, verifies source hashes and starts the external editor. It renders an independent preview. For a single media file it asks the editor to re-export `notes.v3` first, then reconstructs timing from that native return. With multiple media files Auto-Editor 31 requires a paid license for timeline re-export. The bridge instead renders the native multitrack project, then reads that same input timeline back. The JSON output distinguishes these with `native_reexport`. A multi-source preview verifies an editor reopen only and may be downscaled by Auto-Editor. Use the MLT path for multi-source native timeline re-export.

For a reproducible outside edit, add `--trim CLIP_ID 2` to remove two tail frames from a native clip before editor import. For an existing external v3 edit use `--edited changed.v3`. Keep track and clip order fixed. v3 has no persistent clip IDs, so the bridge matches by track, ordinal and media URL. Insertions and source substitutions are rejected. Keep a copy of any edited v3 before reusing an output name.

## Limits of native interchange

The native timeline is for editing media and checking timing. Generated titles, captions, grades, reframing, fades, gain automation and locks stay with the OTIO and base. Native previews do not reproduce the finished look or mix. Audio in-points in frame-based editors round to the nearest frame. The bridge retains exact source sample residuals from OTIO on return. Use the Cutline master renderer and verify its decoded output for release. An external editor cannot enforce a Cutline lock. The merge gate can reject edits to it.
