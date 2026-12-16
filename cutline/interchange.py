"""A conservative, identity-preserving OTIO exchange subset.

The OTIO document supplies timing. Cutline's saved snapshot supplies source
identity, locks and editorial intent. A failed merge never mutates either.
"""

import hashlib
import json
import math
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import opentimelineio as otio

from .media import AUDIO, TRACKS
from .compiler import validate

RT = otio.opentime.RationalTime
TR = otio.opentime.TimeRange
NS = "org.cutline"
MISSING = object()


def _fingerprint(project):
    payload = json.dumps(project, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _lanes(project):
    """Put overlapping titles on separate OTIO tracks."""
    for kind in TRACKS:
        rows = []
        clips = [clip for clip in project["clips"] if clip["track"] == kind]
        for clip in sorted(clips, key=lambda c: (c["start"], c["id"])):
            for row in rows:
                if row[-1]["start"] + row[-1]["length"] <= clip["start"]:
                    row.append(clip)
                    break
            else:
                if rows and kind not in ("graphics", "captions"):
                    raise ValueError(f"overlapping {kind} clips")
                rows.append([clip])
        for i, row in enumerate(rows):
            yield kind, f"{kind}.{i}" if i else kind, row


def _meta(project, key, **managed):
    meta = deepcopy(project.get("otio_metadata", {}).get(key, {}))
    if managed:
        meta[NS] = {**meta.get(NS, {}), **managed}
    return meta


def _document(project):
    rate = float(Fraction(project["rate"]))
    sr = project["sample_rate"]
    timeline = otio.schema.Timeline(
        name=project["title"],
        metadata=_meta(
            project,
            "timeline",
            base=_fingerprint(project),
            rate=project["rate"],
            sample_rate=sr,
            width=project["width"],
            height=project["height"],
        ),
    )
    timeline.tracks.metadata.update(_meta(project, "stack"))
    for kind, name, row in _lanes(project):
        audio = kind in AUDIO
        unit = sr if audio else rate
        track = otio.schema.Track(
            name=name,
            kind="Audio" if audio else "Video",
            metadata=_meta(project, f"track/{name}", track=kind),
        )
        cursor = 0
        for c in row:
            cid = c["id"]
            if c["start"] > cursor:
                gap = otio.schema.Gap(duration=RT(c["start"] - cursor, rate))
                gap.metadata.update(_meta(project, f"gap/{cid}"))
                track.append(gap)
            ref_meta = _meta(project, f"media/{cid}")
            if c.get("source") is None:
                ref = otio.schema.GeneratorReference(
                    generator_kind="Text",
                    parameters={"text": c["text"]},
                    metadata=ref_meta,
                )
            else:
                src = project["sources"][c["source"]]
                available = src["samples" if audio else "frames"]
                ref = otio.schema.ExternalReference(
                    target_url=src["path"],
                    available_range=TR(RT(0, unit), RT(available, unit)),
                    metadata=_meta(project, f"media/{cid}", sha256=src["sha256"]),
                )
            extra = {key: c[key] for key in ("grade", "zoom", "gain", "fade") if key in c}
            clip = otio.schema.Clip(
                name=cid,
                media_reference=ref,
                source_range=TR(RT(c["in"], unit), RT(c["length"], rate)),
                metadata=_meta(
                    project,
                    f"clip/{cid}",
                    id=cid,
                    locks=c.get("locks", []),
                    source=c.get("source"),
                    group=c["group"],
                    **extra,
                ),
            )
            track.append(clip)
            cursor = c["start"] + c["length"]
        timeline.tracks.append(track)
    return timeline


def export_otio(p, path):
    """Write a .otio plus an exact, immutable-by-contract .base.json sibling."""
    path = Path(path)
    if path.suffix != ".otio":
        raise ValueError("Use a .otio filename")
    doc = otio.adapters.write_to_string(_document(p), adapter_name="otio_json")
    path.with_suffix(".base.json").write_text(json.dumps(p, indent=2) + "\n", encoding="utf8")
    path.write_text(doc + "\n", encoding="utf8")


def _ticks(value, rate):
    exact = value.value * rate / value.rate
    if not math.isclose(exact, round(exact), rel_tol=0, abs_tol=1e-6):
        raise ValueError(f"off-grid edit at {exact} ticks, rate {rate}")
    return round(exact)


def _inspect(base, incoming, warnings):
    """Build incoming clips without trusting IDs, locks or URLs as new data."""
    rate = float(Fraction(base["rate"]))
    old = {c["id"]: c for c in base["clips"]}
    lanes = {name: (kind, {c["id"] for c in row}) for kind, name, row in _lanes(base)}
    original = json.loads(otio.adapters.write_to_string(_document(base), adapter_name="otio_json"))
    doc = json.loads(otio.adapters.write_to_string(incoming, adapter_name="otio_json"))
    metadata = deepcopy(base.get("otio_metadata", {}))
    edited = {}

    def collect(tag, obj, original_obj):
        if obj.get("effects"):
            names = ", ".join(
                effect.get("effect_name") or effect["OTIO_SCHEMA"] for effect in obj["effects"]
            )
            warnings.append(f"{tag}: unsupported effects ({names})")
        if obj.get("enabled") is False:
            raise ValueError(f"{tag}: disabled items unsupported")
        other = deepcopy(obj["metadata"])
        if NS in original_obj["metadata"]:
            for key, value in original_obj["metadata"][NS].items():
                if key in base.get("otio_metadata", {}).get(tag, {}).get(NS, {}):
                    continue
                if other.get(NS, {}).get(key, MISSING) != value:
                    raise ValueError(f"{tag}: changed or missing {NS}.{key}")
                del other[NS][key]
            if not other.get(NS):
                other.pop(NS, None)
        if other:
            metadata[tag] = other
        else:
            metadata.pop(tag, None)

    collect("timeline", doc, original)
    collect("stack", doc["tracks"], original["tracks"])
    if doc["global_start_time"] is not None or incoming.tracks.source_range is not None:
        raise ValueError("unsupported global or stack offset")
    seen = set()
    orig_tracks = {t["name"]: t for t in original["tracks"]["children"]}
    for track, raw in zip(incoming.tracks, doc["tracks"]["children"]):
        name = track.name
        if name not in lanes or name in seen or not isinstance(track, otio.schema.Track):
            raise ValueError(f"unknown or duplicate track {name}")
        seen.add(name)
        kind, ids = lanes[name]
        prior = orig_tracks[name]
        if track.kind != prior["kind"] or track.source_range is not None:
            raise ValueError(f"{name}: unsupported track type or offset")
        collect(f"track/{name}", raw, prior)
        orig_clips = {
            item["name"]: item
            for item in prior["children"]
            if item["OTIO_SCHEMA"].startswith("Clip.")
        }
        cursor = 0
        pending_gap = None
        for item, data in zip(track, raw["children"]):
            if isinstance(item, otio.schema.Gap):
                if pending_gap is not None:
                    raise ValueError(f"{name}: consecutive gaps")
                pending_gap = data
                n = _ticks(item.duration(), rate)
                if n < 0:
                    raise ValueError(f"{name}: negative gap")
                cursor += n
                continue
            if not isinstance(item, otio.schema.Clip) or item.source_range is None:
                raise ValueError(f"{name}: unsupported item {type(item).__name__}")
            cid = data["metadata"].get(NS, {}).get("id")
            if cid not in ids or cid in edited:
                raise ValueError(f"{name}: missing, new, moved or duplicate ID {cid}")
            if pending_gap is not None:
                collect(f"gap/{cid}", pending_gap, {"metadata": {}})
                pending_gap = None
            prev = orig_clips[cid]
            collect(f"clip/{cid}", data, prev)
            key = prev["active_media_reference_key"]
            if data["active_media_reference_key"] != key or list(data["media_references"]) != [key]:
                raise ValueError(f"{cid}: changed media references")
            ref = data["media_references"][key]
            expected = prev["media_references"][key]
            collect(f"media/{cid}", ref, expected)
            if ref["OTIO_SCHEMA"] != expected["OTIO_SCHEMA"] or ref.get(
                "target_url"
            ) != expected.get("target_url"):
                raise ValueError(f"{cid}: changed source, realign in Cutline first")
            c = deepcopy(old[cid])
            if c.get("source") is None:
                if ref.get("generator_kind") != "Text":
                    raise ValueError(f"{cid}: unsupported generator")
                c["text"] = ref["parameters"]["text"]
                if kind == "captions" and c["text"] != old[cid]["text"]:
                    raise ValueError(f"{cid}: correct speech against the transcript in Cutline")
            unit = base["sample_rate"] if kind in AUDIO else rate
            c["in"] = _ticks(item.source_range.start_time, unit)
            c["length"] = _ticks(item.source_range.duration, rate)
            c["start"] = cursor
            if c["length"] <= 0 or c["in"] < 0:
                raise ValueError(f"{cid}: invalid range")
            cursor += c["length"]
            edited[cid] = c
        if pending_gap is not None:
            raise ValueError(f"{name}: trailing gap unsupported")
    if seen != set(lanes):
        raise ValueError("missing track, cannot distinguish deletion from import loss")
    if warnings:
        raise ValueError("unsupported effects require review before merge")
    return edited, metadata


def _merge_value(before, local, remote, tag):
    if remote == before or local == remote:
        return local
    if local == before:
        return remote
    if (
        isinstance(local, dict)
        and isinstance(remote, dict)
        and (before is MISSING or isinstance(before, dict))
    ):
        before = {} if before is MISSING else before
        result = {}
        for key in sorted(before.keys() | local.keys() | remote.keys()):
            value = _merge_value(
                before.get(key, MISSING),
                local.get(key, MISSING),
                remote.get(key, MISSING),
                f"{tag}.{key}",
            )
            if value is not MISSING:
                result[key] = value
        return result
    raise ValueError(f"{tag}: both local and external edits")


def reconcile(local, base_path, incoming_path):
    """Three-way merge. Timing fields form an atomic unit per clip."""
    conflicts, warnings = [], []
    result = {"project": local, "conflicts": conflicts, "warnings": warnings}
    base = json.loads(Path(base_path).read_text(encoding="utf8"))
    merged = deepcopy(local)
    try:
        incoming = otio.adapters.read_from_file(str(incoming_path), adapter_name="otio_json")
        edits, metadata = _inspect(base, incoming, warnings)
        if any(base[k] != local[k] for k in ("rate", "sample_rate", "width", "height")):
            raise ValueError("local sequence settings changed")
        meta = _merge_value(
            base.get("otio_metadata", {}), local.get("otio_metadata", {}), metadata, "otio_metadata"
        )
        if meta:
            merged["otio_metadata"] = meta
        else:
            merged.pop("otio_metadata", None)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
        otio.exceptions.OTIOError,
    ) as exc:
        conflicts.append(str(exc))
        return result

    by_id = {c["id"]: c for c in merged["clips"]}
    for b in base["clips"]:
        cid = b["id"]
        here, there = by_id.get(cid), edits.get(cid)
        if there == b or here == there:
            continue
        if b.get("locks") or (here and here.get("locks")):
            conflicts.append(f"{cid}: protected by {(here or {}).get('locks') or b['locks']}")
            continue
        if here is None or (there is None and here != b):
            conflicts.append(f"{cid}: delete versus edit")
            continue
        if there is None:
            merged["clips"].remove(here)
            continue
        src = b.get("source")
        if src and local["sources"].get(src, {}).get("sha256") != base["sources"][src]["sha256"]:
            conflicts.append(f"{cid}: original media replaced locally")
            continue
        keys = ("start", "length", "in", "source", "track", "group")
        if (
            any(here.get(k) != b.get(k) for k in keys)
            and any(there.get(k) != b.get(k) for k in keys)
            and any(there.get(k) != here.get(k) for k in keys)
        ):
            conflicts.append(f"{cid}: both local and external timing changed")
            continue
        try:
            here.update(_merge_value(b, here, there, cid))
        except ValueError as exc:
            conflicts.append(str(exc))
    if not conflicts:
        try:
            validate(merged)
            result["project"] = merged
        except (ValueError, KeyError, TypeError) as exc:
            conflicts.append(str(exc))
    return result
