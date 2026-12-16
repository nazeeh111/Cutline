"""Source fingerprints, rational clocks, decoded evidence and sync."""

import hashlib
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np

SR = 48000
AUDIO = ("dialogue", "ambience", "music")
TRACKS = ("picture", *AUDIO, "graphics", "captions")


def samples(p, frame):
    return round(Fraction(frame * SR, 1) / Fraction(p["rate"]))


def span(p, c):
    return samples(p, c["start"] + c["length"]) - samples(p, c["start"])


def file_at(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()) or Path(name).is_absolute():
        raise ValueError("Use relative media paths within the project directory")
    if not path.is_file() or any(part.startswith(".") for part in Path(name).parts):
        raise ValueError(f"Missing or hidden project media: {name}")
    return path


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(*args, cwd=None):
    r = subprocess.run(
        [str(x) for x in args], capture_output=True, cwd=cwd, check=False
    )
    if r.returncode:
        raise ValueError(
            r.stderr.decode(errors="replace")[-1400:] or f"{args[0]} failed"
        )
    return r.stdout


def ff(*args, cwd=None):
    return run(
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        "-protocol_whitelist",
        "file,pipe",
        *args,
        cwd=cwd,
    )


def pcm(path):
    data = ff(
        "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", SR, "-f", "f32le", "pipe:1"
    )
    return np.frombuffer(data, dtype="<f4")


def probe(path, name, rate):
    data = json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_frames",
            "-show_entries",
            "stream:frame=best_effort_timestamp,stream_index",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            path,
        )
    )
    out = {"path": name, "sha256": sha(path), "frames": 0, "samples": 0}
    streams = data["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if video:
        # Some MOV edit lists include a trailing encoder frame in avg_frame_rate.
        # Check decoded timestamps instead of treating that header as the clock.
        stamps = [
            int(f["best_effort_timestamp"])
            for f in data["frames"]
            if f["stream_index"] == video["index"]
        ]
        count = len(stamps)
        base = Fraction(video["time_base"])
        rates = [
            Fraction(video[k])
            for k in ("r_frame_rate", "avg_frame_rate")
            if video[k] != "0/0"
        ]
        fps = next(
            (
                r
                for r in rates
                if r > 0
                and all(
                    abs((pts - stamps[0]) * base - i / r) <= base
                    for i, pts in enumerate(stamps)
                )
            ),
            None,
        )
        if not count or not fps:
            raise ValueError(f"Conform variable frame rate media to CFR first: {name}")
        out.update(
            width=video["width"],
            height=video["height"],
            rate=str(fps),
            time_base=video["time_base"],
            source_frames=count,
            frames=round(count * Fraction(rate) / fps),
        )
    if audio:
        out.update(samples=len(pcm(path)), source_sample_rate=int(audio["sample_rate"]))
        if (
            video
            and abs(
                float(audio.get("start_time", 0)) - float(video.get("start_time", 0))
            )
            > 0.001
        ):
            raise ValueError(
                f"Conform staggered stream starts to zero before editing: {name}"
            )
    if not video and not audio:
        raise ValueError("No usable streams")
    return out


def pictures(path, rate, first, length, w=80, h=46):
    b = ff(
        "-i",
        path,
        "-vf",
        f"setpts=PTS-STARTPTS,fps={rate},trim=start_frame={first}:end_frame={first + length},scale={w}:{h}:flags=area,format=gray",
        "-an",
        "-f",
        "rawvideo",
        "pipe:1",
    )
    return np.frombuffer(b, dtype=np.uint8).reshape(-1, h, w)


def align(reference, replacement):
    """Find a unique constant audio delay. Confirm the same lag near both ends."""
    n = min(len(reference), len(replacement))
    if n < 1024:
        raise ValueError("Too little common audio to align")
    width = min(n // 3, SR * 4)
    lags = []
    scores = []
    for start in [n // 6, n * 5 // 6 - width]:
        x = reference[start : start + width].astype(float)
        x -= x.mean()
        if np.linalg.norm(x) < 0.001:
            continue
        begin = max(0, start - SR * 30)
        y = replacement[begin : start + width + SR * 30].astype(float)
        size = 1 << (len(y) + width - 1).bit_length()
        corr = np.fft.irfft(np.fft.rfft(y, size) * np.fft.rfft(x[::-1], size), size)[
            width - 1 : len(y)
        ]
        energy = np.r_[0, np.cumsum(y * y)]
        corr /= np.linalg.norm(x) * np.sqrt(
            np.maximum(1e-12, energy[width:] - energy[:-width])
        )
        k = int(corr.argmax())
        score = float(corr[k])
        corr[max(0, k - 32) : k + 33] = 0
        if score < 0.7 or corr.max() > score * 0.98:
            raise ValueError(
                "Ambiguous audio alignment. Check for repeated material or changed speech"
            )
        lags.append(k + begin - start)
        scores.append(score)
    if len(lags) != 2 or abs(lags[0] - lags[1]) > 2:
        raise ValueError("No consistent sync across both audio anchors")
    return round(sum(lags) / 2), round(min(scores), 5)


def evidence(frames, sound):
    if not len(frames):
        raise ValueError("No picture in selected range")
    data = frames.astype("float32") / 255
    motion = float(np.abs(np.diff(data, axis=0)).mean()) if len(data) > 1 else 0
    detail = float(np.abs(np.diff(data, axis=2)).mean())
    exposure = float(data.mean())
    clipped = float((np.abs(sound) > 0.995).mean()) if len(sound) else 0
    rms = float(np.sqrt(np.mean(np.square(sound)))) if len(sound) else 0
    edge = np.concatenate([data[:, :, :5], data[:, :, -5:]], axis=2)
    quiet_edges = float(edge.std()) < float(data.std()) * 0.75
    score = (
        2 * detail
        - abs(exposure - 0.47) * 0.35
        - min(motion, 0.45) * 0.45
        + min(0.15, rms)
        - clipped * 4
    )
    return {
        k: round(v, 6)
        for k, v in dict(
            score=score,
            detail=detail,
            motion=motion,
            exposure=exposure,
            clipping=clipped,
            rms=rms,
            zoom=1.045 if quiet_edges and motion < 0.04 else 1.0,
        ).items()
    }
