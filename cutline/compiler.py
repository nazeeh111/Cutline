"""Deterministic decisions on an explicit, time-addressed brief."""

import copy
import re
from fractions import Fraction
from pathlib import Path

import numpy as np

from .media import (
    AUDIO,
    SR,
    TRACKS,
    align,
    evidence,
    file_at,
    pcm,
    pictures,
    probe,
    samples,
    sha,
    span,
)


def validate(p, root=None):
    fps = Fraction(p["rate"])
    if str(p["rate"]) not in (str(fps), f"{fps.numerator}/{fps.denominator}"):
        raise ValueError("Use a canonical rational frame rate")
    if not 1 <= fps <= 120 or p["sample_rate"] != SR:
        raise ValueError("Unsupported clock")
    for n in (p["width"], p["height"]):
        if type(n) != int or n % 2 or not 32 <= n <= 8192:
            raise ValueError("Expected even canvas dimensions")
    if root is not None:
        for s in p["sources"].values():
            if sha(file_at(root, s["path"])) != s["sha256"]:
                raise ValueError(
                    "Source identity changed. Use replace with the original still available: "
                    + s["path"]
                )
    ids = set()
    ends = {}
    for c in sorted(p["clips"], key=lambda x: x["start"]):
        track = c["track"]
        if track not in TRACKS or c["id"] in ids:
            raise ValueError("Unknown track or duplicate ID")
        ids.add(c["id"])
        if (
            any(type(c[k]) != int or c[k] < 0 for k in ("start", "length", "in"))
            or not c["length"]
        ):
            raise ValueError("Invalid interval " + c["id"])
        if ends.get(track, 0) > c["start"]:
            raise ValueError("Overlapping " + track)
        ends[track] = c["start"] + c["length"]
        for k, lo, hi in [
            ("zoom", 1, 3),
            ("grade", -0.3, 0.3),
            ("gain", 0, 8),
            ("fade", 0, SR * 10),
        ]:
            if k in c and (type(c[k]) not in (int, float) or not lo <= c[k] <= hi):
                raise ValueError("Invalid " + k)
        if track in ("graphics", "captions"):
            if not c.get("text", "").strip():
                raise ValueError("Empty text")
            continue
        s = p["sources"][c["source"]]
        audio = track in AUDIO
        if (
            c["in"] + (span(p, c) if audio else c["length"])
            > s["samples" if audio else "frames"]
        ):
            raise ValueError("Insufficient source handles for " + c["id"])
    if not ends.get("picture") or max(ends.values()) > ends["picture"]:
        raise ValueError("Timeline must end with picture")
    return p


def mapping(p):
    """Half-open edit and source ranges. Audio always in conformed samples."""
    for c in p["clips"]:
        s = p["sources"].get(c["source"], {})
        a, b = c["start"], c["start"] + c["length"]
        r = {
            "id": c["id"],
            "record_frames": [a, b],
            "record_samples": [samples(p, a), samples(p, b)],
            "time_seconds": [str(Fraction(x) / Fraction(p["rate"])) for x in (a, b)],
            "source_sha256": s.get("sha256"),
        }
        i = c["in"]
        if c["track"] in AUDIO:
            r["source_samples"] = [i, i + span(p, c)]
            r["native_sample_positions"] = [
                str(Fraction(x * s["source_sample_rate"], SR))
                for x in r["source_samples"]
            ]
        elif c["track"] == "picture":
            r["conformed_frames"] = [i, i + c["length"]]
            r["native_frame_positions"] = [
                str(x * Fraction(s["rate"]) / Fraction(p["rate"]))
                for x in r["conformed_frames"]
            ]
        else:
            r["text"] = c["text"]
        if c["track"] == "captions":
            # Text follows the recorded group without claiming word-level alignment.
            link = next(
                (
                    x
                    for x in p["clips"]
                    if x["track"] == "dialogue"
                    and x["group"] == c["group"]
                    and x["start"] <= a
                    and x["start"] + x["length"] >= b
                ),
                None,
            )
            if link:
                r["dialogue_sha256"] = p["sources"][link["source"]]["sha256"]
                r["dialogue_samples"] = [
                    link["in"] + samples(p, t) - samples(p, link["start"])
                    for t in (a, b)
                ]
        yield r


def compile_brief(brief, root):
    root = Path(root)
    fps = Fraction(str(brief.get("rate", "25/1")))
    p = dict(
        version=1,
        title=brief["title"],
        rate=f"{fps.numerator}/{fps.denominator}",
        sample_rate=SR,
        revision=0,
        can_undo=False,
        clips=[],
        sources={},
        decisions={},
    )
    for key, name in brief["sources"].items():
        p["sources"][key] = probe(file_at(root, name), name, fps)
    original = next((s for s in p["sources"].values() if s["frames"]), None)
    if not original:
        raise ValueError("Supply at least one camera source")
    p.update(
        width=brief.get("width", original["width"]),
        height=brief.get("height", original["height"]),
    )
    audio = {}

    def sound(key):
        if key not in audio:
            s = p["sources"][key]
            audio[key] = pcm(root / s["path"]) if s["samples"] else np.array([])
        return audio[key]

    def inspect(t, cover=False):
        key = t["source"]
        i = t["in"]
        n = t["length"]
        if (
            type(i) != int
            or type(n) != int
            or i < 0
            or n <= 0
            or i + n > p["sources"][key]["frames"]
        ):
            raise ValueError("Candidate outside source: " + key)
        wav = t.get("audio", key)
        a = t.get("audio_in", samples(p, i))
        if wav and wav != key and "audio_in" not in t and not cover:
            delay, confidence = align(sound(key), sound(wav))
            a += delay
            t["sync"] = {"delay": delay, "confidence": confidence}
        segment = (
            sound(wav)[a : a + samples(p, n)] if wav and not cover else np.array([])
        )
        if (
            not cover
            and wav
            and (a < 0 or (len(sound(wav)) and len(segment) < samples(p, n) - 1))
        ):
            raise ValueError("Recorder interval outside source")
        frames = pictures(root / p["sources"][key]["path"], p["rate"], i, n)
        ev = evidence(frames, segment)
        if len(segment):
            # Use low energy at a boundary as a safe place to reveal the camera.
            window = min(len(segment) // 2, SR // 3)
            ev["head_energy"] = float(np.mean(np.abs(segment[:window])))
            ev["tail_energy"] = float(np.mean(np.abs(segment[-window:])))
        return t, ev, a

    def add(track, key, i, start, length, suffix="", **style):
        p["clips"].append(
            dict(
                id=f"{group}.{track}{suffix}",
                track=track,
                source=key,
                start=start,
                length=length,
                group=group,
                locks=locks.copy(),
                **{"in": i},
                **style,
            )
        )

    cursor = 0
    for beat in copy.deepcopy(brief["beats"]):
        group = beat["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", group) or group in p["decisions"]:
            raise ValueError("Invalid beat ID")
        locks = list(beat.get("protect", []))
        candidates = beat.get("takes", [])
        if "find" in beat:
            for source, cues in brief["transcripts"].items():
                for cue in cues:
                    if beat["find"].casefold() in cue["text"].casefold():
                        candidates.append(
                            {
                                "source": source,
                                "in": cue["in"],
                                "length": cue["length"],
                                "text": cue["text"],
                            }
                        )
        if not candidates:
            raise ValueError("No supplied speech or takes match " + group)
        choices = [inspect(t) for t in candidates]
        take, ev, a = max(choices, key=lambda c: c[1]["score"])
        n = take["length"]
        key = take["source"]
        wav = take.get("audio", key)
        decision = p["decisions"][group] = {
            "selected": take,
            "evidence": [{"take": t, "metrics": e} for t, e, _ in choices],
        }
        first = take["in"]
        split = 0
        if beat.get("broll") and not locks and n >= 10:
            covers = [inspect(t, True) for t in beat["broll"]]
            cover, metrics, _ = max(
                covers, key=lambda c: c[1]["detail"] + min(0.08, c[1]["motion"])
            )
            # Keep dialogue continuous while cutting picture to illustrative footage.
            if metrics["detail"] > 0.003:
                split = min(n // 3, cover["length"])
                lead = ev.get("head_energy", 0) >= ev.get("tail_energy", 0)
                at = 0 if lead else n - split
                add(
                    "picture",
                    cover["source"],
                    cover["in"],
                    cursor + at,
                    split,
                    ".cover",
                    zoom=metrics["zoom"],
                )
                decision.update(
                    cut="J" if lead else "L", cover=cover, cover_evidence=metrics
                )
                if lead:
                    first += split
            else:
                decision["rejected_cover"] = metrics
        add(
            "picture",
            key,
            first,
            cursor + (split if decision.get("cut") == "J" else 0),
            n - split,
            zoom=1 if locks else ev["zoom"],
            grade=beat.get("grade", 0),
        )
        if wav and p["sources"][wav]["samples"]:
            gain = min(1.6, max(0.5, 0.12 / max(ev["rms"], 0.001)))
            add(
                "dialogue",
                wav,
                a,
                cursor,
                n,
                gain=round(gain, 5),
                fade=96 if ev["rms"] > 0.03 else 240,
            )
        cues = take.get("cues", [])
        if take.get("text"):
            cues = [{"start": 0, "length": n, "text": take["text"]}]
        for j, cue in enumerate(cues):
            if cue["start"] < 0 or cue["length"] + cue["start"] > n:
                raise ValueError("Caption outside take")
            add(
                "captions",
                None,
                0,
                cursor + cue["start"],
                cue["length"],
                f".{j}",
                text=cue["text"],
            )
        if beat.get("graphic"):
            add(
                "graphics",
                None,
                0,
                cursor,
                min(n, round(fps * 3)),
                text=beat["graphic"],
            )
        cursor += n
    for track in ("ambience", "music"):
        if track in brief:
            bed = brief[track]
            group = "bed_" + track
            locks = list(bed.get("protect", []))
            add(
                track,
                bed["source"],
                bed.get("in", 0),
                0,
                cursor,
                gain=bed.get("gain", 0.14),
                fade=min(SR, samples(p, cursor) // 4),
            )
    return validate(p)


def _ripple(p, c, head, tail, remove):
    group = [x for x in p["clips"] if x["group"] == c["group"]]
    a = min(x["start"] for x in group)
    b = max(x["start"] + x["length"] for x in group)
    if remove:
        head, tail = b - a, 0
    if (
        type(head) != int
        or type(tail) != int
        or min(head, tail) < 0
        or not 0 < head + tail <= b - a
        or (not remove and head + tail == b - a)
    ):
        raise ValueError("Invalid trim")
    result = []
    for x in p["clips"]:
        start = x["start"]
        end = start + x["length"]
        if x["group"] == c["group"]:
            left, right = max(start, a + head), min(end, b - tail)
            if right <= left:
                continue
            if x["track"] in AUDIO:
                x["in"] += samples(p, left) - samples(p, start)
            elif x["track"] == "picture":
                x["in"] += left - start
            x.update(start=left - head, length=right - left)
            if "manual trim" not in x["locks"]:
                x["locks"].append("manual trim")
        elif start >= b:
            x["start"] -= head + tail
        elif end > a:
            if x["track"] not in ("music", "ambience") or start > a or end < b:
                raise ValueError("Unlinked overlapping clip " + x["id"])
            x["length"] -= head + tail
            if x["length"] == 0:
                continue
        result.append(x)
    p["clips"] = result


def _replace(p, op, root):
    alias = op["source"]
    old = p["sources"][alias]
    before = file_at(root, old["path"])
    if sha(before) != old["sha256"]:
        raise ValueError("Original bytes required for alignment")
    after = file_at(root, op["path"])
    new = probe(after, op["path"], p["rate"])
    if new["sha256"] == old["sha256"]:
        delta, score = 0, 1.0
    else:
        if not old["samples"] or not new["samples"]:
            raise ValueError("Need matching scratch audio for replacement")
        delta, score = align(pcm(before), pcm(after))
    shift = round(delta * Fraction(p["rate"]) / SR)
    if old["frames"] and abs(delta - samples(p, shift)) > 2:
        raise ValueError("Subframe picture offset needs review")
    for x in p["clips"]:
        if x["source"] == alias:
            x["in"] += shift if x["track"] == "picture" else delta
    new["alignment"] = dict(
        previous=old["sha256"], samples=delta, frames=shift, confidence=score
    )
    p["sources"][alias] = new


def changes(old, new):
    a, b = ({x["id"]: x for x in p["clips"]} for p in [old, new])

    def bounds(x):
        return [x["start"], x["start"] + x["length"]] if x else None

    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        if x != y or (
            x
            and x["source"]
            and old["sources"][x["source"]] != new["sources"].get(x["source"])
        ):
            yield dict(id=k, before=bounds(x), after=bounds(y))


def breaks(p, wave, start, length, parts):
    """Approximate cue boundaries from supplied text and nearby quiet frames."""
    if len(parts) > length:
        raise ValueError("More cues than frames")
    weights = [len(x.split()) for x in parts]
    edges = [start]
    radius = max(1, round(Fraction(p["rate"]) / 3))
    for j in range(1, len(parts)):
        target = start + round(length * sum(weights[:j]) / sum(weights))
        low = max(edges[-1] + 1, target - radius)
        high = min(start + length - len(parts) + j, target + radius)
        if low > high:
            raise ValueError("Insufficient space between cues")

        def cost(f):
            at = samples(p, f) - samples(p, start)
            return (
                float(np.mean(np.abs(wave[max(0, at - 960) : at + 960])))
                + 0.002 * abs(f - target) / radius
            )

        edges.append(min(range(low, high + 1), key=cost))
    return edges + [start + length]


def revise(project, op, root):
    """Pure proposal. A rejected transaction never returns a partially altered project."""
    p = copy.deepcopy(project)
    root = Path(root)
    try:
        kind = op["op"]
        if kind == "replace":
            _replace(p, op, root)
        else:
            c = next((c for c in p["clips"] if c["id"] == op["id"]), None)
            if not c:
                raise ValueError("Unknown clip")
            if kind in ("trim", "remove"):
                if c["track"] in ("ambience", "music"):
                    raise ValueError("Select an editorial beat")
                _ripple(p, c, op.get("head", 0), op.get("tail", 0), kind == "remove")
            elif kind in ("lock", "unlock"):
                for x in p["clips"]:
                    if c["group"] == x["group"]:
                        x["locks"] = (
                            sorted(set(x["locks"] + ["manual"]))
                            if kind == "lock"
                            else []
                        )
            elif kind == "grade" and c["track"] == "picture":
                c["grade"] = float(op["grade"])
                c["locks"].append("grade")
            elif kind == "realign" and c["track"] == "captions":
                # Corrected text comes exclusively from the caller. Bind new cues
                # to local energy minima while preserving the recorded utterance.
                parts = op["lines"]
                if not parts or any(
                    not isinstance(t, str) or not t.strip() for t in parts
                ):
                    raise ValueError("Supply one or more corrected lines")
                speech = next(
                    (
                        x
                        for x in p["clips"]
                        if x["group"] == c["group"] and x["track"] == "dialogue"
                    ),
                    None,
                )
                if not speech:
                    raise ValueError("No linked recording")
                src = p["sources"][speech["source"]]
                path = file_at(root, src["path"])
                if sha(path) != src["sha256"]:
                    raise ValueError("Recording changed")
                start = c["start"]
                first = speech["in"] + samples(p, start) - samples(p, speech["start"])
                if (
                    first < speech["in"]
                    or start + c["length"] > speech["start"] + speech["length"]
                ):
                    raise ValueError("Caption outside recording")
                wave = pcm(path)[first : first + span(p, c)]
                edges = breaks(p, wave, start, c["length"], parts)
                p["clips"].remove(c)
                for j, (a, b, line) in enumerate(zip(edges, edges[1:], parts)):
                    p["clips"].append(
                        {
                            **c,
                            "start": a,
                            "length": b - a,
                            "text": line,
                            "id": c["id"] + (f".split{j}" if j else ""),
                        }
                    )
            elif kind == "correct" and c["track"] == "captions":
                c["text"] = op["text"].strip()
                # Timing corrections are bounded by the supplied source utterance.
                c["start"] = op.get("start", c["start"])
                c["length"] = op.get("length", c["length"])
                if not any(
                    x["group"] == c["group"]
                    and x["track"] in ("dialogue", "picture")
                    and x["start"] <= c["start"]
                    and c["start"] + c["length"] <= x["start"] + x["length"]
                    for x in p["clips"]
                ):
                    raise ValueError("Correction outside recorded utterance")
            elif kind == "revise":
                # Re-evaluate only this beat. Keep all downstream addresses stable.
                block = [x for x in p["clips"] if x["group"] == c["group"]]
                start = min(x["start"] for x in block)
                beat = {**op["beat"], "id": c["group"]}
                used = {
                    t[k]
                    for t in beat.get("takes", []) + beat.get("broll", [])
                    for k in ("source", "audio")
                    if t.get(k)
                }
                part = compile_brief(
                    dict(
                        title=p["title"],
                        rate=p["rate"],
                        sources={
                            k: v["path"] for k, v in p["sources"].items() if k in used
                        },
                        beats=[beat],
                        width=p["width"],
                        height=p["height"],
                    ),
                    root,
                )
                if any(
                    s["sha256"] != p["sources"][k]["sha256"]
                    for k, s in part["sources"].items()
                ):
                    raise ValueError("Source identity changed. Use replace first")
                if max(x["start"] + x["length"] for x in block) - start != max(
                    x["start"] + x["length"] for x in part["clips"]
                ):
                    raise ValueError("Duration change requires an explicit ripple")
                for x in part["clips"]:
                    x["start"] += start
                p["clips"] = [x for x in p["clips"] if x not in block] + part["clips"]
                p["decisions"].update(part["decisions"])
            else:
                raise ValueError("Unsupported operation for this track")
        diff = list(changes(project, p))
        touched = {d["id"] for d in diff}
        errors = [
            x["id"] + " locked by " + ", ".join(x["locks"])
            for x in project["clips"]
            if x["id"] in touched and x["locks"] and kind not in ("unlock", "lock")
        ]
        if not errors:
            validate(p)
        p.update(revision=project["revision"] + 1, can_undo=True)
        return dict(project=project if errors else p, changes=diff, conflicts=errors)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return dict(project=project, changes=[], conflicts=[str(exc)])
