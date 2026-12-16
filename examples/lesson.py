"""Produce original, CC BY instructional footage. Requires Pillow and CMU Flite."""

from pathlib import Path
import subprocess
import json
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from cutline.media import ff, pcm

LINES = [
    (
        "Listen for the clap",
        "Two recorders can start at different times. Look for the clap on both tracks.",
    ),
    (
        "Measure the gap",
        "The second peak is seven frames late. At twenty five frames per second, that is point two eight seconds.",
    ),
    (
        "Move the recording",
        "Slide the recording seven frames to the left. Keep the picture where it is.",
    ),
    (
        "Check both ends",
        "The peaks now match. Check another sound near the end to catch drift.",
    ),
]
RATE = 25
W, H = 1280, 720
INK = "#141b22"
TEAL = "#6ae1ce"
GOLD = "#ffbd65"


def prepare(root, voice, font):
    root.mkdir(parents=True, exist_ok=True)
    faces = {n: ImageFont.truetype(font, n) for n in (18, 22, 26, 44, 56)}
    audio = []
    beats = []
    offsets = []
    rng = np.random.default_rng(71)
    wave = np.abs(rng.normal(size=310)) * 0.018
    for center in (72, 195):
        wave[center : center + 30] += rng.uniform(0.45, 1.0, 30) * np.exp(
            -np.arange(30) / 10.0
        )
    wave[72] = wave[195] = 1
    for j, (title, line) in enumerate(LINES):
        subprocess.run([voice, "-t", line, "-o", str(root / "voice.wav")], check=True)
        words = pcm(root / "voice.wav")
        n = (len(words) + 1919) // 1920 + 20
        offsets.append((len(audio), n))
        audio.extend(np.pad(words, (1920 * 8, 1920 * (n - 8) - len(words))))
        take = {
            "source": "desk",
            "in": offsets[-1][0] // 1920,
            "length": n,
            "text": line,
        }
        beats.append(
            dict(
                id=f"step{j + 1}",
                takes=[take],
                protect=["demonstration"] if j == 2 else [],
            )
        )
        audio.extend(np.zeros(1920 * 12))
    track = root / "sound.f32"
    np.array(audio, dtype="<f4").tofile(track)
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-s",
        "1280x720",
        "-r",
        "25",
        "-i",
        "-",
        "-f",
        "f32le",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-i",
        str(track),
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "14",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "alac",
        str(root / "lesson.mp4"),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for j, ((title, line), (_, n)) in enumerate(zip(LINES, offsets)):
        for k in range(n + 12):
            t = min(k / n, 1.0)
            progress = 0 if j < 2 else 1 if j == 3 else np.clip((t - 0.15) * 2.1, 0, 1)
            gap = 7 * (1 - progress**2 * (3 - 2 * progress))
            im = Image.new("RGB", (W, H), INK)
            d = ImageDraw.Draw(im)

            def label(x, y, s, n, color="white", anchor="lm"):
                d.text((x, y), s, font=faces[n], fill=color, anchor=anchor)

            label(65, 61, "FIELD NOTES    /    AUDIO SYNC", 22, TEAL)
            label(1210, 61, f"0{j + 1}   /   04", 22, "#b7c4c7", "rm")
            label(63, 144, title, 56)
            label(1210, 144, f"+{gap:.0f} f     {gap / 25:.2f} s", 26, GOLD, "rm")
            for tick in range(0, 41):
                x = 240 + tick * 24
                d.line((x, 220, x, 503), fill="#35414b" if tick % 5 == 0 else "#202933")
                if tick % 5 == 0:
                    label(x, 209, str(tick), 18, "#8b9ca0", "mm")
            for y, name, shift, color in [
                (302, "Camera", 0, TEAL),
                (432, "Recorder", gap, GOLD),
            ]:
                label(66, y, name, 26, color)
                for i, v in enumerate(wave):
                    x = 240 + i * 3 + round(24 * shift)
                    if x < 1200:
                        dy = round(v * 52) + 1
                        d.line((x, y - dy, x, y + dy), fill=color, width=2)
                px = 456 + round(24 * shift)
                d.line((px, y - 60, px, y + 60), fill="white", width=2)
            if 0 < gap and j in (1, 2):
                d.line((456, 367, 456 + gap * 24, 367), fill=GOLD, width=3)
            if j == 3:
                d.rectangle((808, 231, 842, 501), outline=TEAL, width=2)
            d.line((65, 531, 1210, 531), fill="#38434a")
            d.line((65, 531, 65 + 1145 * (j + t) / 4, 531), fill=TEAL, width=4)
            proc.stdin.write(im.tobytes())
    proc.stdin.close()
    if proc.wait():
        raise ValueError("Source encode failed")
    brief = dict(
        title="Seven frames late",
        rate="25/1",
        sources={"desk": "lesson.mp4"},
        beats=beats,
    )
    (root / "brief.json").write_text(json.dumps(brief, indent=2) + "\n")
    (root / "CREDITS.txt").write_text(
        "Seven frames late • Cutline contributors • CC BY 4.0\nhttps://creativecommons.org/licenses/by/4.0/\nOriginal instructional motion graphics and scripted CMU Flite narration. Waveforms illustrate a 7-frame offset. Cutline removes inter-take holds and adds captions and gain envelopes.\n"
    )


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), *sys.argv[2:])
