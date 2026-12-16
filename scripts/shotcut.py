"""OTIO -> Shotcut XML -> MLT's melt process -> OTIO.

Only the generated playlist graph is accepted. Melt opens the native
project and serializes it again, including separate audio tracks.
"""

import argparse
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import opentimelineio as otio
from auto_editor import channels, conform, to_native


def props(parent, values):
    for key, value in values.items():
        ET.SubElement(parent, "property", name=key).text = str(value)


def read_props(node):
    return {p.get("name"): p.text for p in node.findall("property")}


def build(timeline, media, trim):
    rate = Fraction(media["timebase"])
    width, height = media["resolution"]
    aspect = Fraction(width, height)
    root = ET.Element("mlt", LC_NUMERIC="C", title="Shotcut project", producer="main_bin")
    ET.SubElement(
        root,
        "profile",
        width=str(width),
        height=str(height),
        progressive="1",
        sample_aspect_num="1",
        sample_aspect_den="1",
        display_aspect_num=str(aspect.numerator),
        display_aspect_den=str(aspect.denominator),
        frame_rate_num=str(rate.numerator),
        frame_rate_den=str(rate.denominator),
        colorspace="709",
    )
    props(ET.SubElement(root, "playlist", id="main_bin"), {"xml_retain": 1})
    length = max(item["start"] + item["dur"] for item in media["v"][0])
    props(
        ET.SubElement(root, "producer", id="black"),
        {"mlt_service": "color", "resource": "#000000", "length": length, "eof": "pause"},
    )
    bg = ET.SubElement(root, "playlist", id="background")
    ET.SubElement(bg, "entry", producer="black", **{"in": "0", "out": str(length - 1)})
    tractor = ET.Element("tractor", id="main", **{"in": "0", "out": str(length - 1)})
    props(tractor, {"shotcut": 1, "shotcut:projectAudioChannels": 2})
    ET.SubElement(tractor, "track", producer="background")
    indexes = {"v": 0, "a": 0}
    mix = []
    count = 0
    for chan, (track, clips) in enumerate(channels(timeline), 1):
        audio = track.kind == "Audio"
        kind = "a" if audio else "v"
        row = media[kind][indexes[kind]]
        indexes[kind] += 1
        playlist = ET.Element("playlist", id=f"lane{chan}")
        props(
            playlist, {"shotcut:name": track.name, "shotcut:audio" if audio else "shotcut:video": 1}
        )
        cursor = 0
        for item, clip in zip(row, clips, strict=True):
            cid = clip.metadata["org.cutline"]["id"]
            dur = item["dur"]
            if trim and cid == trim[0]:
                if not 0 < int(trim[1]) < dur:
                    raise ValueError("Invalid trim")
                dur -= int(trim[1])
                count += 1
            if item["start"] > cursor:
                ET.SubElement(playlist, "blank", length=str(item["start"] - cursor))
            cursor = item["start"] + dur
            chain = ET.SubElement(root, "chain", id=f"clip{chan}_{cursor}")
            props(
                chain,
                {
                    "resource": item["src"],
                    "mlt_service": "avformat",
                    "eof": "pause",
                    "video_index" if audio else "audio_index": -1,
                    "cutline_id": cid,
                    "caption": cid,
                },
            )
            ET.SubElement(
                playlist,
                "entry",
                producer=chain.get("id"),
                **{"in": str(item["offset"]), "out": str(item["offset"] + dur - 1)},
            )
        root.append(playlist)
        ET.SubElement(
            tractor, "track", producer=playlist.get("id"), hide="video" if audio else "audio"
        )
        if audio:
            mix.append(chan)
    if trim and count != 1:
        raise ValueError("Expected a unique media clip ID")
    for chan in mix:
        props(
            ET.SubElement(tractor, "transition"),
            {"a_track": 0, "b_track": chan, "mlt_service": "mix", "always_active": 1, "sum": 1},
        )
    root.append(tractor)
    return root


def parse(doc, root, timeline, original):
    data = deepcopy(original)
    profile = doc.find("profile")
    if Fraction(int(profile.get("frame_rate_num")), int(profile.get("frame_rate_den"))) != Fraction(
        data["timebase"]
    ):
        raise ValueError("MLT changed frame rate")
    nodes = {el.get("id"): el for el in doc if el.get("id")}
    lanes = {p.get("id"): p for p in doc.findall("playlist")}
    indexes = {"v": 0, "a": 0}
    for index, (track, clips) in enumerate(channels(timeline), 1):
        kind = "a" if track.kind == "Audio" else "v"
        row = data[kind][indexes[kind]]
        indexes[kind] += 1
        j = cursor = 0
        for entry in lanes[f"lane{index}"]:
            if entry.tag == "property":
                continue
            if entry.tag == "blank":
                cursor += int(entry.get("length"))
                continue
            if entry.tag != "entry":
                raise ValueError(f"Unsupported playlist item {entry.tag}")
            chain = nodes[entry.get("producer")]
            fields = read_props(chain)
            if fields.get("cutline_id") != clips[j].metadata["org.cutline"]["id"]:
                raise ValueError("Lost clip identity")
            if (root / fields["resource"]).resolve() != (root / row[j]["src"]).resolve():
                raise ValueError("MLT relinked media")
            start = int(entry.get("in", "0"))
            length = int(entry.get("out")) - start + 1
            row[j].update(offset=start, dur=length, start=cursor)
            cursor += length
            j += 1
        if j != len(row):
            raise ValueError("MLT changed clip count")
    return data


def xml_write(doc, path):
    ET.indent(doc)
    ET.ElementTree(doc).write(path, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trim", nargs=2, metavar=("ID", "TAIL_FRAMES"))
    parser.add_argument("--melt", default="melt", help="Path to the MLT melt executable")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    root = source.parent
    if (
        source == output
        or output.parent != root
        or source.suffix != ".otio"
        or output.suffix != ".otio"
    ):
        parser.error("Use distinct OTIO filenames in the same project directory")
    timeline = otio.adapters.read_from_file(str(source))
    media = to_native(timeline, root)
    native = output.with_suffix(".edit.mlt") if args.trim else source.with_suffix(".mlt")
    returned = output.with_suffix(".mlt")
    xml_write(build(timeline, media, args.trim), native)
    exe = Path(args.melt).resolve() if "/" in args.melt else args.melt
    # MLT otherwise serializes a single nested XML reference, concealing edits.
    env = {**os.environ, "MLT_XML_DEEP": "1"}
    if isinstance(exe, Path) and exe.parent.name == "MacOS":
        app = exe.parent.parent
        env.update(MLT_REPOSITORY=str(app / "PlugIns/mlt"), MLT_DATA=str(app / "Resources/mlt"))
    subprocess.run(
        [
            exe,
            native.name,
            "-consumer",
            f"xml:{returned.name}",
            "time_format=frames",
            "no_meta=1",
            "no_root=1",
            "store=shotcut",
        ],
        check=True,
        cwd=root,
        env=env,
        timeout=120,
    )
    doc = ET.parse(returned).getroot()
    actual = parse(doc, root, timeline, media)
    conform(timeline, media, actual)
    otio.adapters.write_to_file(timeline, str(output))
    # Remove absolute local paths from the XML emitted by the editor.
    doc.attrib.pop("root", None)
    for element in doc.iter():
        if element.text and element.text.startswith(str(root) + "/"):
            element.text = element.text[len(str(root)) + 1 :]
    xml_write(doc, returned)
    print(
        json.dumps(
            {
                "editor": "MLT melt",
                "version": doc.get("version"),
                "native": native.name,
                "reopened": returned.name,
                "otio": output.name,
            }
        )
    )


if __name__ == "__main__":
    main()
