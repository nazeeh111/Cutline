"""Decode outputs independently. Anchor every cut to the original manifests."""

import json
from fractions import Fraction

import numpy as np

from .compiler import validate
from .media import pcm, pictures, run, samples, sha, span


def offset(reference, decoded, at, radius=4800):
    """Normalized correlation against a short, non-silent source anchor."""
    a = max(0, at - radius)
    y = decoded[a : at + len(reference) + radius].astype(float)
    x = reference.astype(float)
    x -= x.mean()
    if len(y) < len(x) or np.linalg.norm(x) < 0.001:
        return None
    n = 1 << (len(x) + len(y) - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(y, n) * np.fft.rfft(x[::-1], n), n)[
        len(x) - 1 : len(y)
    ]
    power = np.r_[0, np.cumsum(y * y)]
    corr /= np.linalg.norm(x) * np.sqrt(
        np.maximum(1e-10, power[len(x) :] - power[: -len(x)])
    )
    k = int(corr.argmax())
    return dict(sample=at, lag=k + a - at, correlation=round(float(corr[k]), 5))


def verify(p, root, film):
    validate(p, root)
    rate = Fraction(p["rate"])
    n = max(c["start"] + c["length"] for c in p["clips"])
    meta = json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "stream=width,height,time_base:frame=best_effort_timestamp",
            "-of",
            "json",
            film,
        )
    )
    stream = meta["streams"][0]
    timebase = Fraction(stream["time_base"])
    stamps = [int(f["best_effort_timestamp"]) * timebase for f in meta["frames"]]
    errors = []
    if len(stamps) != n or any(
        abs(t - i / rate) > timebase / 2 for i, t in enumerate(stamps)
    ):
        errors.append("Incorrect presentation clock or frame count")
    if (stream["width"], stream["height"]) != (p["width"], p["height"]):
        errors.append("Wrong dimensions")
    movie = pictures(film, p["rate"], 0, n)
    decoded = pcm(film)
    if not samples(p, n) - 1 <= len(decoded) <= samples(p, n) + 2048:
        errors.append("Unexpected audio duration")
    source_audio = {}
    source_video = {}
    checks = []
    for c in p["clips"]:
        key = c["source"]
        a = c["start"]
        i = c["in"]
        length = c["length"]
        check = dict(id=c["id"], locks=c["locks"])
        if c["track"] == "picture":
            if key not in source_video:
                s = p["sources"][key]
                source_video[key] = pictures(
                    root / s["path"], p["rate"], 0, s["frames"]
                )
            # Exclude title-safe top and caption band. Use all frames for locked spans.
            ids = np.arange(length) if c["locks"] else np.unique([0, length - 1])
            original = source_video[key][i + ids, 10:32, 6:74].astype(float)
            test = movie[a + ids, 10:32, 6:74].astype(float)
            mae = np.abs(original + c.get("grade", 0) * 255 - test).mean(axis=(1, 2))
            check.update(
                frames=len(ids),
                max_luma_mae=round(float(mae.max()), 3),
                boundaries=[a, a + length - 1],
            )
            if mae.max() > 14:
                errors.append(c["id"] + " source mismatch or unsupported framing")
        elif c["track"] == "dialogue":
            if key not in source_audio:
                source_audio[key] = pcm(root / p["sources"][key]["path"])
            audio = source_audio[key][i : i + span(p, c)]
            size = min(len(audio) // 4, 4800)
            anchors = []
            for region in np.array_split(np.arange(len(audio)), 3):
                if size < 256:
                    continue
                # The highest energy window in each third avoids testing silent pads.
                choices = region[: len(region) // size * size].reshape(-1, size)
                j = int(choices[np.argmax((audio[choices] ** 2).mean(axis=1)), 0])
                hit = offset(audio[j : j + size], decoded, samples(p, a) + j)
                if hit:
                    anchors.append(hit)
            check.update(anchors=anchors)
            if not anchors or any(
                abs(z["lag"]) > 2 or z["correlation"] < 0.72 for z in anchors
            ):
                errors.append(c["id"] + " missing or mismatched audio anchor")
        else:
            continue
        checks.append(check)
    return dict(
        ok=not errors,
        errors=errors,
        sha256=sha(film),
        rate=p["rate"],
        frames=len(stamps),
        decoded_samples=len(decoded),
        expected_samples=samples(p, n),
        checks=checks,
    )
