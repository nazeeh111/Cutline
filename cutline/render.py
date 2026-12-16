"""Conform from verified original streams, never from a proxy."""

import os
import textwrap
from pathlib import Path
from tempfile import TemporaryDirectory

from .compiler import validate
from .media import AUDIO, SR, ff, samples, span


def render(p, root, output, *, proxy=False):
    root = Path(root).resolve()
    output = Path(output).resolve()
    validate(p, root)
    if output.suffix.lower() not in (".mov", ".mp4"):
        raise ValueError("Use .mov or .mp4")
    if output in [(root / s["path"]).resolve() for s in p["sources"].values()]:
        raise ValueError("Refusing to overwrite a source")
    master = output.suffix.lower() == ".mov" and not proxy
    pixfmt = "yuv422p10le" if master else "yuv420p"
    w, h = p["width"], p["height"]
    if proxy and w > 854:
        h, w = round(h * 854 / w / 2) * 2, 854
    end = max(c["start"] + c["length"] for c in p["clips"])
    rate = p["rate"]
    n = samples(p, end)
    args = []
    inputs = {}
    for key, s in p["sources"].items():
        if any(c["source"] == key for c in p["clips"]):
            inputs[key] = len(inputs)
            args += ["-i", root / s["path"]]
    graph = []
    audio = []
    visual = []
    cursor = 0
    with TemporaryDirectory(dir=output.parent, ignore_cleanup_errors=True) as tmp:
        for j, c in enumerate(sorted(p["clips"], key=lambda x: x["start"])):
            track = c["track"]
            i = c["in"]
            a = c["start"]
            b = a + c["length"]
            k = inputs.get(c["source"])
            if track == "picture":
                if a > cursor:
                    graph.append(
                        f"color=black:s={w}x{h}:r={rate},trim=end_frame={a - cursor},setsar=1[v{len(visual)}]"
                    )
                    visual.append(f"[v{len(visual)}]")
                zoom = c.get("zoom", 1)
                grade = c.get("grade", 0)
                sw, sh = round(w * zoom / 2) * 2, round(h * zoom / 2) * 2
                f = (
                    f"[{k}:v:0]setpts=PTS-STARTPTS,fps={rate},trim=start_frame={i}:end_frame={i + b - a},"
                    f"setpts=PTS-STARTPTS,scale={sw}:{sh}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                    f"pad={sw}:{sh}:(ow-iw)/2:(oh-ih)/2,crop={w}:{h},setsar=1,format={pixfmt}"
                )
                if grade:
                    f += f",eq=brightness={grade}"
                graph.append(f + f"[v{len(visual)}]")
                visual.append(f"[v{len(visual)}]")
                cursor = b
            elif track in AUDIO:
                length = span(p, c)
                fade = min(int(c.get("fade", 0)), length // 2)
                f = (
                    f"[{k}:a:0]aresample={SR},aformat=sample_fmts=fltp:channel_layouts=stereo,"
                    f"atrim=start_sample={i}:end_sample={i + length},asetpts=PTS-STARTPTS,volume={c.get('gain', 1)}"
                )
                if fade:
                    f += f",afade=t=in:ss=0:ns={fade},afade=t=out:ss={length - fade}:ns={fade}"
                graph.append(f + f",adelay={samples(p, a)}S:all=1[a{j}]")
                audio.append(f"[a{j}]")
        graph.append(
            "".join(visual)
            + f"concat=n={len(visual)}:v=1:a=0,settb=expr=1/({rate}),setpts=N[v]"
        )
        v = "v"
        for j, c in enumerate(p["clips"]):
            if c["track"] not in ("graphics", "captions"):
                continue
            title = c["track"] == "graphics"
            size = max(12, round(h * (0.043 if title else 0.049)))
            text = "\n".join(
                textwrap.wrap(c["text"], max(8, int(w * 0.86 / size / 0.62)))
            )
            Path(tmp, f"{j}.txt").write_text(text, encoding="utf-8")
            a = c["start"]
            b = a + c["length"] - 1
            x, y = ("w*0.05", "h*0.08") if title else ("(w-text_w)/2", "h-text_h-h*.09")
            color = "0xFFCB78" if title else "white"
            graph.append(
                f"[{v}]drawtext=textfile={j}.txt:expansion=none:fontcolor={color}:fontsize={size}:"
                f"box=1:boxcolor=black@0.76:boxborderw={round(size * 0.28)}:x={x}:y={y}:"
                f"enable='between(n,{a},{b})'[t{j}]"
            )
            v = f"t{j}"
        f = (
            "".join(audio) + f"amix=inputs={len(audio)}:normalize=0"
            if audio
            else f"anullsrc=r={SR}:cl=stereo"
        )
        graph.append(f + f",apad=whole_len={n},atrim=end_sample={n},asetpts=N/SR/TB[a]")
        codec = (
            [
                "-c:v",
                "prores_ks",
                "-profile:v",
                "3",
                "-pix_fmt",
                "yuv422p10le",
                "-c:a",
                "pcm_s24le",
            ]
            if master
            else [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast" if proxy else "fast",
                "-crf",
                "15" if not proxy else "24",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
            ]
        )
        result = Path(tmp) / output.name
        ff(
            *args,
            "-filter_complex",
            ";".join(graph),
            "-map",
            f"[{v}]",
            "-map",
            "[a]",
            "-r",
            rate,
            "-ar",
            SR,
            *codec,
            "-map_metadata",
            "-1",
            result,
            cwd=tmp,
        )
        os.replace(result, output)
    return output
