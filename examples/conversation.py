"""Prepare the CC BY conversation project from the verified Supercut archive."""

import json
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile
from cutline.media import ff, sha

DIGEST = "1cfc66539da467204201d86c667347c32320510f90d9c97393317f1918b921a6"
CREDIT = """Tears of Steel (CC) Blender Foundation | mango.blender.org
Project Mango, 2012. Music by Joram Letwory.
https://mango.blender.org/ • https://creativecommons.org/licenses/by/3.0/
Source footage trimmed and encoded by Supercut for its sample project
https://github.com/pungme/supercut-sample-footage/releases/tag/sample-footage-v1
Cutline edit: excerpts, reassembly, separate decoded 48 kHz WAV tracks,
new timing, gain envelopes, framing, titles, captions and H.264 export.
Source clips and this edit are provided under CC BY 3.0.
The separate WAVs are derived from the soundtrack, not a location recording.
"""


def prepare(archive, root):
    if sha(archive) != DIGEST:
        raise ValueError("Unexpected archive")
    root.mkdir(parents=True, exist_ok=True)
    (root / "CREDITS.txt").write_text(CREDIT)
    sources = {}
    with ZipFile(archive) as z:
        for alias, code in [
            ("celia", "B001"),
            ("thom", "C001"),
            ("profile", "C002"),
            ("city", "A002"),
        ]:
            name = next(f for f in z.namelist() if f"S12_{code}_" in f)
            with z.open(name) as src, (root / f"{alias}.mov").open("wb") as out:
                shutil.copyfileobj(src, out)
            sources[alias] = f"{alias}.mov"
            ff(
                "-i",
                root / sources[alias],
                "-map",
                "0:a:0",
                "-ar",
                48000,
                "-c:a",
                "pcm_s24le",
                root / f"{alias}.wav",
            )
            sources[alias + "_mix"] = f"{alias}.wav"
    beats = []

    def line(key, src, i, n, text=None, protect=None, **kwargs):
        t = {
            "source": src,
            "in": i,
            "length": n,
            "audio": src + "_mix",
            "audio_in": i * 2000,
        }
        if text:
            t["text"] = text
        beats.append(dict(id=key, takes=[t], protect=protect or [], **kwargs))

    line("place", "city", 5, 72, graphic="THE BRIDGE    /    Tears of Steel")
    line("heart", "celia", 0, 55, "You broke my heart.", ["quote"])
    line("reply", "thom", 0, 37, "I know.")
    line("earth", "celia", 67, 48, "You forgot me on Earth.")
    line("reply2", "thom", 49, 29, "I know.")
    line("threat", "celia", 127, 56, "I should just crush you.")
    line("pause", "thom", 90, 144, "I’m…", ["reaction"])
    line("sorry", "profile", 0, 121, "I’m sorry.", ["quote"])
    line("hold", "celia", 195, 72, graphic="Blender Foundation   /   CC BY 3.0")
    brief = dict(title="The Bridge", rate="24/1", sources=sources, beats=beats)
    (root / "brief.json").write_text(json.dumps(brief, indent=2) + "\n")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
