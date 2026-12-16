"""Reopen a shipped handoff, compare its OTIO return and decode its film."""

import argparse
import xml.etree.ElementTree as ET
from shotcut import parse
from pathlib import Path
import json
import sys
from cutline import validate
from cutline.interchange import reconcile
from cutline.project import read
from cutline.verify import verify
from auto_editor import conform, to_native
import opentimelineio as otio


def check(root, film):
    p = validate(read(root / "edit.cut.json"), root)
    base = read(root / "edit.base.json")
    if base != p:
        raise ValueError("Mismatch between saved edit and OTIO base")
    timeline = otio.adapters.read_from_file(str(root / "edit.otio"))
    expected = to_native(timeline, root.resolve())
    native = "reopened.v3" if (root / "reopened.v3").is_file() else "edit.v3"
    actual = read(root / native)
    conform(timeline, expected, actual)
    if any(expected[k] != actual[k] for k in ("a", "v")):
        raise ValueError("Native return changed source mapping")
    for filename in ("edit.mlt", "shotcut.mlt"):
        lanes = parse(ET.parse(root / filename).getroot(), root, timeline, expected)
        if lanes != expected:
            raise ValueError(f"Changed MLT mapping in {filename}")
    rejected = reconcile(p, root / "edit.base.json", root / "conflict.otio")
    if rejected["project"] != p or not any(
        "protected" in x for x in rejected["conflicts"]
    ):
        raise ValueError("An outside edit bypassed a lock")
    if (root / "outside.otio").is_file():
        change = reconcile(p, root / "edit.base.json", root / "outside.otio")
        delta = [
            (x["id"], x["length"] - y["length"])
            for x, y in zip(p["clips"], change["project"]["clips"])
            if x != y
        ]
        if change["conflicts"] or delta != [("step4.dialogue", 2)]:
            raise ValueError("Unexpected native Auto-Editor trim")
    results = {}
    for name in ["reopened.otio", "shotcut.otio"]:
        result = reconcile(p, root / "edit.base.json", root / name)
        if (
            result["conflicts"]
            or result["warnings"]
            or result["project"]["clips"] != p["clips"]
        ):
            raise ValueError(
                "Altered or unsupported handoff " + name + str(result["conflicts"])
            )
        results[name] = "unchanged"
    report = verify(result["project"], root, film)
    report.update(
        native=native,
        rejected_edits=rejected["conflicts"],
        reopened=results,
        protected=[c["id"] for c in p["clips"] if c["locks"]],
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("film", type=Path)
    args = parser.parse_args()
    result = check(args.root, args.film)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["ok"] else 2)
