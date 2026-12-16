"""A local conform test. See docs/comparison.md for the claim boundary."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import wave
from copy import deepcopy
from pathlib import Path

import numpy as np
import opentimelineio as otio

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = ROOT / ".work/compare"
VIDEO_USE = ROOT / ".work/video-use"
PIN = "43cfc566833548093455c9d4a46bd69913b7e552"
FPS, SAMPLE, SPF = 25, 48000, 1920
REASON = "B tail changed on both branches"


def ff(*args, data=None):
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *map(str, args)],
        input=data,
        stdout=subprocess.PIPE,
        check=True,
        cwd=WORK,
    ).stdout


def fixture():
    """Per-frame visual codes and unique recorder noise, distinguishable from scratch."""
    for i, take in enumerate("ABC"):
        rng = np.random.default_rng(i)
        noise = rng.integers(-12000, 12000, 75 * SPF, dtype="<i2")
        with wave.open(str(WORK / f"{take}.wav"), "wb") as f:
            f.setparams((1, 2, SAMPLE, 0, "NONE", "NONE"))
            f.writeframes(noise.tobytes())
        # Black frames decode to 0. The upper band has a 10-bit source-frame address.
        codes = np.arange(75) + 100 * (i + 1)
        bars = np.where(codes[:, None] & (1 << np.arange(10)), 235, 16)
        frames = np.broadcast_to(bars.repeat(64, axis=1)[:, None, :], (75, 360, 640))
        pictures = frames.astype("u1")
        for n in range(75):
            pictures[n, 190:, :] = rng.integers(20, 220, (10, 32)).repeat(17, 0).repeat(20, 1)
        for pad, name in [(0, take)] + ([(7, "Bnew")] if take == "B" else []):
            pixels = np.pad(pictures, [(pad, 0), (0, 0), (0, 0)])
            ff(
                "-f",
                "rawvideo",
                "-pix_fmt",
                "gray",
                "-s",
                "640x360",
                "-r",
                FPS,
                "-i",
                "-",
                "-i",
                f"{take}.wav",
                "-af",
                f"volume=-0.5,adelay={pad * SPF}S",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                14,
                "-c:a",
                "alac",
                name + ".mp4",
                data=pixels.tobytes(),
            )


def decode(path):
    pixels = ff(
        "-i",
        path,
        "-an",
        "-vf",
        "scale=160:90",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "gray",
        "-f",
        "rawvideo",
        "-",
    )
    frames = np.frombuffer(pixels, "u1").reshape(-1, 90, 160)
    return (frames[:, 20, 8::16] > 128) @ (1 << np.arange(10))


def offset():
    before, after = decode("B.mp4"), decode("Bnew.mp4")
    matches = [
        i
        for i in range(1 + len(after) - len(before))
        if np.array_equal(before, after[i : i + len(before)])
    ]
    if len(matches) != 1:
        raise ValueError("ambiguous leader")
    return matches[0]


def verify(path):
    """Read actual PTS, every source frame ID and 3 recorder anchors per shot."""
    pts = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp_time",
            "-of",
            "json",
            path,
        ],
        cwd=WORK,
    )
    clock = np.array([float(f["best_effort_timestamp_time"]) for f in json.loads(pts)["frames"]])
    frames = decode(path)
    expected = np.r_[110:160, 210:255, 310:360]
    mixed = np.frombuffer(
        ff("-i", path, "-vn", "-af", "aresample=48000:first_pts=0", "-ac", 1, "-f", "f32le", "-"), "<f4"
    ).astype(float)
    slips, scores = [], []
    for take, start, length in [("A", 0, 50), ("B", 50, 45), ("C", 95, 50)]:
        with wave.open(str(WORK / f"{take}.wav"), "rb") as f:
            source = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
        for anchor in [2, length // 2, length - 3]:
            pos = (anchor + 10) * SPF
            pattern = source[pos : pos + SPF]
            want = round(clock[start + anchor] * SAMPLE)
            lo = max(want - 4 * SPF, 0)
            window = mixed[lo : want + 5 * SPF]
            peaks = np.correlate(window, pattern, "valid")
            peak = int(peaks.argmax())
            score = peaks[peak] / (np.linalg.norm(pattern) * np.linalg.norm(window[peak : peak + SPF]))
            slips.append(lo + peak - want)
            scores.append(float(score))
    count = min(len(expected), len(frames))
    return {
        "frames": len(frames),
        "wrong_frames": int(np.sum(frames[:count] != expected[:count]))
        + abs(len(expected) - len(frames)),
        "protected_picture": bool(np.array_equal(frames[:50], expected[:50])),
        "picture_time_error_ms": round(
            float(np.max(abs(clock - np.arange(len(clock)) / FPS))) * 1000, 3
        ),
        "samples_from_picture": slips,
        "min_correlation": round(min(scores), 4),
    }


def external(source, target):
    timeline = otio.adapters.read_from_file(str(source))
    touched = []
    for track in timeline.tracks:
        for clip in track.find_clips():
            if clip.name.startswith("B"):
                r = clip.source_range
                d = otio.opentime.RationalTime(47, FPS).rescaled_to(r.duration.rate)
                clip.source_range = otio.opentime.TimeRange(r.start_time, d)
                touched.append(clip.name)
    if len(touched) != 2:
        raise ValueError(f"expected paired strips, got {touched}")
    otio.adapters.write_to_file(timeline, str(target))


def timeline():
    """Native OTIO + linked edit + three-way guard + single-encode FFmpeg conform."""
    RT, Range = otio.opentime.RationalTime, otio.opentime.TimeRange
    base = otio.schema.Timeline("Conform")
    for track, kind, ext in [("picture", "Video", ".mp4"), ("dialogue", "Audio", ".wav")]:
        lane = otio.schema.Track(name=track, kind=kind)
        for take in "ABC":
            lane.append(
                otio.schema.Clip(
                    name=f"{take}.{track}",
                    media_reference=otio.schema.ExternalReference(target_url=take + ext),
                    source_range=Range(RT(10, FPS), RT(50, FPS)),
                    metadata={"locked": take == "A"},
                )
            )
        base.tracks.append(lane)
    b = base.tracks[0][1]
    b.media_reference.target_url = "Bnew.mp4"
    b.source_range = Range(RT(10 + offset(), FPS), RT(50, FPS))
    path = WORK / "timeline.otio"
    otio.adapters.write_to_file(base, str(path))
    local = otio.adapters.read_from_file(str(path))
    for track in local.tracks:
        clip = track[1]
        clip.source_range = Range(clip.source_range.start_time, RT(45, FPS))
    incoming = WORK / "timeline-external.otio"
    external(path, incoming)
    remote = otio.adapters.read_from_file(str(incoming))
    conflicts = []
    for original, mine, theirs in zip(
        base.find_clips(), local.find_clips(), remote.find_clips(), strict=True
    ):
        if original.metadata["locked"] and not original.is_equivalent_to(mine):
            raise ValueError("protected clip changed")
        if original.source_range != theirs.source_range and mine.source_range != theirs.source_range:
            if original.metadata["locked"] or original.source_range != mine.source_range:
                conflicts.append(original.name)
            else:
                mine.source_range = theirs.source_range
    if set(conflicts) != {"B.picture", "B.dialogue"}:
        raise ValueError("expected both conflicts")
    otio.adapters.write_to_file(local, str(WORK / "timeline-local.otio"))
    args, graph, links = [], [], []
    for i, (v, a) in enumerate(zip(*local.tracks, strict=True)):
        for clip in [v, a]:
            args.extend(["-i", clip.media_reference.target_url])
        n = int(v.duration().value)
        x, y = int(v.source_range.start_time.value), int(a.source_range.start_time.value) * SPF
        graph += [
            f"[{2 * i}:v]trim=start_frame={x}:end_frame={x + n},setpts=PTS-STARTPTS[v{i}]",
            (
                f"[{2 * i + 1}:a]atrim=start_sample={y}:end_sample={y + n * SPF},asetpts=PTS-STARTPTS,"
                f"afade=t=in:d=0.03,afade=t=out:st={n / FPS - 0.03}:d=0.03[a{i}]"
            ),
        ]
        links.append(f"[v{i}][a{i}]")
    graph.append("".join(links) + "concat=n=3:v=1:a=1[v][a]")
    ff(
        *args,
        "-filter_complex",
        ";".join(graph),
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-crf",
        18,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "timeline.mp4",
    )


def video_use():
    """External recorder remux, sidecar guard and pinned upstream renderer."""
    edit = WORK / "edit"
    edit.mkdir(exist_ok=True)
    base = {"sources": {}, "ranges": []}

    def attach(take, shift, camera):
        target = f"edit/{camera}.mov"
        ff(
            "-i",
            camera + ".mp4",
            "-i",
            take + ".wav",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-af",
            f"adelay={shift * SPF}S",
            "-c:a",
            "pcm_s16le",
            target,
        )
        base["sources"][take] = camera + ".mov"
        return {"source": take, "start": (10 + shift) / FPS, "end": (60 + shift) / FPS}

    base["ranges"] = [attach(take, 0, take) for take in "ABC"]
    base["ranges"][1] = attach("B", offset(), "Bnew")
    local, incoming = deepcopy(base), deepcopy(base)
    for branch, delta in [(local, 5), (incoming, 3)]:
        branch["ranges"][1]["end"] -= delta / FPS
    for name, doc in [("saved", base), ("edl", local), ("incoming", incoming)]:
        (edit / f"{name}.json").write_text(json.dumps(doc, indent=2))
    if local["ranges"][0] != base["ranges"][0]:
        raise ValueError("protected range changed")
    if len({branch["ranges"][1]["end"] for branch in [local, base, incoming]}) != 3:
        raise ValueError("missing conflict")
    (edit / "project.md").write_text(f"Protect A. {REASON}. Keep local B.\n")
    subprocess.run(
        [
            sys.executable,
            VIDEO_USE / "helpers/render.py",
            "edit/edl.json",
            "--no-subtitles",
            "--no-loudnorm",
            "--fps",
            "25",
            "-o",
            "video_use.mp4",
        ],
        check=True,
        cwd=WORK,
    )


def repair_audio():
    """Reuse the helper's video stream. Conform recorder audio once from its EDL."""
    edl = json.loads((WORK / "edit/edl.json").read_text())
    args, graph, links = [], [], []
    for i, segment in enumerate(edl["ranges"], 1):
        args.extend(["-i", f"edit/{edl['sources'][segment['source']]}"])
        x, y = (round(segment[key] * SAMPLE) for key in ["start", "end"])
        graph.append(
            f"[{i}:a]atrim=start_sample={x}:end_sample={y},asetpts=PTS-STARTPTS,"
            f"afade=t=in:d=0.03,afade=t=out:st={(y - x) / SAMPLE - 0.03}:d=0.03[a{i}]"
        )
        links.append(f"[a{i}]")
    graph.append("".join(links) + f"concat=n={len(links)}:v=0:a=1[a]")
    # Select just the helper's video stream, giving the first frame a zero epoch.
    ff("-i", "video_use.mp4", "-map", "0:v", "-c", "copy", "picture.mp4")
    ff(
        "-i",
        "picture.mp4",
        *args,
        "-filter_complex",
        ";".join(graph),
        "-map",
        "0:v",
        "-map",
        "[a]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "reconform.mp4",
    )


def cutline():
    from cutline import compile_brief, render, revise
    from cutline.interchange import export_otio, reconcile

    brief = {
        "title": "Conform",
        "rate": "25/1",
        "width": 640,
        "height": 360,
        "sources": {
            name: src for t in "ABC" for name, src in [(t, t + ".mp4"), (t + "-audio", t + ".wav")]
        },
        "beats": [
            {
                "id": t,
                "takes": [
                    {"source": t, "in": 10, "length": 50, "audio": t + "-audio", "audio_in": 10 * SPF}
                ],
                "protect": ["demo"] if t == "A" else [],
            }
            for t in "ABC"
        ],
    }
    p = compile_brief(brief, WORK)
    original = deepcopy([c for c in p["clips"] if c["group"] == "A"])
    r = revise(p, {"op": "replace", "source": "B", "path": "Bnew.mp4"}, WORK)
    if r["conflicts"]:
        raise ValueError(r["conflicts"])
    base = WORK / "cutline.otio"
    export_otio(r["project"], base)
    local = revise(r["project"], {"op": "trim", "id": "B.picture", "head": 0, "tail": 5}, WORK)
    if local["conflicts"]:
        raise ValueError(local["conflicts"])
    incoming = WORK / "cutline-external.otio"
    external(base, incoming)
    result = reconcile(local["project"], WORK / "cutline.base.json", incoming)
    if (
        not any("B." in str(msg) for msg in result["conflicts"])
        or local["project"] != result["project"]
    ):
        raise ValueError("missing conflict or local changed")
    if not original or original != [c for c in result["project"]["clips"] if c["group"] == "A"]:
        raise ValueError("protected edit changed")
    (WORK / "cutline-local.json").write_text(json.dumps(result, indent=2))
    render(result["project"], WORK, WORK / "cutline.mp4")


def measure(label, arm):
    start = time.perf_counter()
    arm()
    elapsed = time.perf_counter() - start
    report = dict(workflow=label, elapsed_seconds=round(elapsed, 3), **verify(label + ".mp4"))
    report["passed"] = (
        report["frames"] == 145
        and report["wrong_frames"] == 0
        and report["protected_picture"]
        and report["min_correlation"] >= 0.8
        and report["picture_time_error_ms"] < 0.001
        and max(map(abs, report["samples_from_picture"])) <= 1
    )
    (WORK / (label + ".json")).write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
    return report["passed"]


if __name__ == "__main__":
    arms = {f.__name__: f for f in [video_use, timeline, cutline]}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=[*arms, "all"], default="all", nargs="?")
    args = parser.parse_args()
    if args.arm in ("all", "video_use"):
        version = subprocess.check_output(
            ["git", "-C", VIDEO_USE, "rev-parse", "HEAD"], text=True
        ).strip()
        if version != PIN:
            raise ValueError(f"Expected video-use revision {PIN}, got {version}")
        for helper in ["helpers/render.py", "helpers/grade.py"]:
            pinned = subprocess.check_output(["git", "-C", VIDEO_USE, "show", f"{PIN}:{helper}"])
            if (VIDEO_USE / helper).read_bytes() != pinned:
                raise ValueError(f"Modified helper {helper}")
    WORK.mkdir(parents=True, exist_ok=True)
    WORK = Path(tempfile.mkdtemp(dir=WORK, prefix="run-"))
    print(f"Evidence in {WORK}", flush=True)
    fixture()
    failed = []
    for label, arm in arms.items():
        if args.arm not in ("all", label):
            continue
        if not measure(label, arm):
            if label == "video_use" and measure("reconform", repair_audio):
                continue
            failed.append(label)
    if failed:
        sys.exit(f"Conform failed for {failed}")
