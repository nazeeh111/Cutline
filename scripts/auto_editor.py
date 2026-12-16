#!/usr/bin/env python3
"""Send OTIO picture and audio through the real Auto-Editor CLI.

A v3 timeline has no stable clip IDs. The mapping is by track and clip
ordinal against the input OTIO, validating the source of every returned
clip. Keep the original OTIO and base snapshot.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import opentimelineio as otio


def channels(timeline):
    for track in timeline.tracks:
        if track.name == "picture" or track.kind == "Audio":
            yield track, [c for c in track if isinstance(c, otio.schema.Clip)]


def frame(t, fps):
    return round(t.value * fps / t.rate)


def to_native(timeline, root):
    meta = timeline.metadata["org.cutline"]
    rate = Fraction(meta["rate"])
    data = {
        "version": "3",
        "timebase": f"{rate.numerator}/{rate.denominator}",
        "background": "#000000",
        "resolution": [meta["width"], meta["height"]],
        "samplerate": meta["sample_rate"],
        "layout": "stereo",
        "langs": [],
        "c": [],
        "v": [],
        "a": [],
        "sidecar": [],
    }
    digests = {}
    for track, clips in channels(timeline):
        lane = []
        for clip in clips:
            ref = clip.media_reference
            path = (root / ref.target_url).resolve()
            if not path.is_relative_to(root) or Path(ref.target_url).is_absolute():
                raise ValueError("Expected project-relative media")
            if path not in digests:
                with path.open("rb") as stream:
                    digests[path] = hashlib.file_digest(stream, "sha256").hexdigest()
            if digests[path] != ref.metadata["org.cutline"]["sha256"]:
                raise ValueError(f"Source identity mismatch: {clip.name}")
            fps = float(rate)
            lane.append(
                {
                    "src": ref.target_url,
                    "start": frame(clip.range_in_parent().start_time, fps),
                    "dur": frame(clip.source_range.duration, fps),
                    "offset": frame(clip.source_range.start_time, fps),
                    "stream": 0,
                }
            )
        data["a" if track.kind == "Audio" else "v"].append(lane)
        data["langs"].append("und")
    data["templateFile"] = data["v"][0][0]["src"]
    return data


def conform(timeline, expected, actual):
    """Map only supported v3 timing edits. Preserve sample residuals."""
    for field in (
        "version",
        "templateFile",
        "timebase",
        "resolution",
        "samplerate",
        "c",
        "sidecar",
    ):
        if actual.get(field) != expected[field]:
            raise ValueError(f"Unsupported editor change: {field}")
    for key in ("v", "a"):
        if len(actual[key]) != len(expected[key]):
            raise ValueError("Track count changed")
    rate = Fraction(expected["timebase"])
    fps = float(rate)
    indexes = {"v": 0, "a": 0}
    time = otio.opentime.RationalTime
    for track, clips in channels(timeline):
        key = "a" if track.kind == "Audio" else "v"
        index = indexes[key]
        indexes[key] += 1
        row = actual[key][index]
        if len(row) != len(clips):
            raise ValueError(f"Clip count changed on {track.name}")
        rebuilt = []
        cursor = 0
        for clip, before, new in zip(clips, expected[key][index], row):
            if set(before) != set(new) or new["src"] != before["src"] or new["stream"] != 0:
                raise ValueError(f"{clip.name}: source change or unsupported effect")
            start, dur, offset = new["start"], new["dur"], new["offset"]
            if (
                any(type(n) is not int for n in (start, dur, offset))
                or start < cursor
                or dur <= 0
                or offset < 0
            ):
                raise ValueError(f"{clip.name}: invalid editor timing")
            if start > cursor:
                rebuilt.append(otio.schema.Gap(duration=time(start - cursor, fps)))
            first = clip.source_range.start_time
            shift = offset - before["offset"]
            delta = round(shift * expected["samplerate"] / rate) if key == "a" else shift
            clip.source_range = otio.opentime.TimeRange(
                time(first.value + delta, first.rate), time(dur, fps)
            )
            rebuilt.append(clip)
            cursor = start + dur
        if row != expected[key][index]:
            del track[:]
            track.extend(rebuilt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("returned", type=Path)
    edits = parser.add_mutually_exclusive_group()
    edits.add_argument("--trim", nargs=2, metavar=("CLIP_ID", "TAIL_FRAMES"))
    edits.add_argument("--edited", type=Path, help="Reopen an independently edited .v3 instead")
    args = parser.parse_args()
    source, returned = args.source.resolve(), args.returned.resolve()
    root = source.parent
    if (
        source == returned
        or returned.parent != root
        or source.suffix != ".otio"
        or returned.suffix != ".otio"
    ):
        parser.error("Use distinct .otio filenames in the project folder")
    timeline = otio.adapters.read_from_file(str(source))
    original = to_native(timeline, root)
    editor = ["auto-editor"] if shutil.which("auto-editor") else ["stackplus-leaf", "auto-editor"]
    version = subprocess.check_output([*editor, "--version"], text=True, cwd=root).strip()
    native = (
        returned.with_suffix(".edit.v3") if args.trim or args.edited else source.with_suffix(".v3")
    )
    edited = returned.with_suffix(".v3")
    preview = returned.with_suffix(".preview.mp4")
    if any(
        (root / c["src"]).resolve() == preview.resolve()
        for k in ("v", "a")
        for lane in original[k]
        for c in lane
    ):
        parser.error("Choose another output name to protect the source")
    if args.edited:
        data = json.loads(args.edited.read_text())
        conform(timeline.clone(), original, data)
    else:
        data = json.loads(json.dumps(original))
    if args.trim:
        target, frames = args.trim
        indexes = {"a": 0, "v": 0}
        matches = 0
        for track, clips in channels(timeline):
            key = "a" if track.kind == "Audio" else "v"
            for clip, item in zip(clips, data[key][indexes[key]]):
                if clip.metadata["org.cutline"]["id"] == target:
                    if not 0 < int(frames) < item["dur"]:
                        parser.error("Invalid trim")
                    item["dur"] -= int(frames)
                    matches += 1
            indexes[key] += 1
        if matches != 1:
            parser.error("Expected one picture or audio clip ID")
    native.write_text(json.dumps({**original, "v": data["v"], "a": data["a"]}, indent=2) + "\n")
    paths = {c["src"] for key in ("a", "v") for lane in data[key] for c in lane}
    # Auto-Editor 31 restricts multi-source timeline export. Its video
    # renderer opens the actual multi-source timeline without this option.
    if len(paths) == 1:
        subprocess.run(
            [*editor, native.name, "--export", "v3", "-o", edited.name], cwd=root, check=True
        )
        render_input = edited
    else:
        render_input = native
    subprocess.run(
        [*editor, render_input.name, "--no-open", "--progress", "none", "-o", preview.name],
        cwd=root,
        check=True,
    )
    actual = json.loads(render_input.read_text())
    conform(timeline, original, actual)
    otio.adapters.write_to_file(timeline, str(returned))
    report = {
        "editor": "Auto-Editor",
        "version": version,
        "native_reexport": len(paths) == 1,
        "render_input": render_input.name,
        "preview": preview.name,
        "otio": returned.name,
        "sources": len(paths),
    }
    print(json.dumps(report))


if __name__ == "__main__":
    main()
