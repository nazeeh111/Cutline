"""Build allowlisted release files with no home paths, cache or undo history."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import json
import subprocess
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]


def archive(dest, paths, entry=False):
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
        if entry:
            z.writestr(
                "__main__.py",
                "from cutline.cli import main\nraise SystemExit(main())\n",
            )
        for path, name in paths:
            if path.is_symlink():
                raise ValueError("Unexpected symlink")
            if path.suffix in (".json", ".v3", ".otio", ".mlt", ".txt", ".js", ".py"):
                text = path.read_text()
                if any(
                    x in text
                    for x in (
                        "/Users/",
                        "/private/tmp/",
                        "file://",
                        "github_pat_",
                        "ghp_",
                    )
                ):
                    raise ValueError(f"Local or private data in {name}")
            z.write(path, name)
    with ZipFile(dest) as z:
        if z.testzip():
            raise ValueError("Corrupt archive")


def package(films, dest):
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["uv", "build", "--offline", "--wheel", "--out-dir", dest], cwd=ROOT, check=True
    )
    assets = [dest / "cutline_studio-0.1.0-py3-none-any.whl"]
    for name in ("install.sh", "install.ps1"):
        shutil.copyfile(ROOT / "installers" / name, dest / name)
        assets.append(dest / name)
    pyz = dest / "cutline.pyz"
    archive(
        pyz,
        [
            (p, str(p.relative_to(ROOT)))
            for p in sorted((ROOT / "cutline").glob("*.py"))
            + sorted((ROOT / "cutline/static").glob("*"))
        ]
        + [(ROOT / "LICENSE", "LICENSE")],
        True,
    )
    assets.append(pyz)
    for key in ("lesson", "conversation"):
        folder = films / key
        film = films / (key + ".mp4")
        report = ROOT / "docs/checks" / (key + ".json")
        checks = json.loads(report.read_text())
        if (
            not checks["ok"]
            or hashlib.sha256(film.read_bytes()).hexdigest() != checks["sha256"]
        ):
            raise ValueError("Film has not passed verification")
        names = [
            "CREDITS.txt",
            "brief.json",
            "edit.cut.json",
            "edit.otio",
            "edit.base.json",
            "edit.v3",
            "reopened.otio",
            "conflict.otio",
        ]
        if key == "lesson":
            names += ["reopened.v3", "outside.otio", "outside.v3"]
        if "shotcut.otio" in checks["reopened"]:
            names += ["edit.mlt", "shotcut.mlt", "shotcut.otio"]
        names += [
            s["path"]
            for s in json.loads((folder / "edit.cut.json").read_text())[
                "sources"
            ].values()
        ]
        bundle = dest / (key + "-editable.zip")
        archive(
            bundle,
            [(folder / name, key + "/" + name) for name in names]
            + [(report, key + "/checks.json")],
        )
        shutil.copyfile(film, dest / film.name)
        assets.extend([bundle, dest / film.name])
    with (dest / "SHA256SUMS").open("w") as out:
        for path in sorted(assets):
            with path.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            print(digest, path.name, sep="  ", file=out)


if __name__ == "__main__":
    package(*[Path(s).resolve() for s in sys.argv[1:]])
