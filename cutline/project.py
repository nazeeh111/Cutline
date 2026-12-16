"""Atomic project transactions with persistent, project-local history."""

import json
import os
import tempfile
from pathlib import Path

from .compiler import changes, revise, validate
from .media import sha
from .render import render


def write(path, obj):
    data = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf-8", delete=False
    ) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class Project:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.root = self.path.parent
        self.cache = self.root / ".cutline" / self.path.name
        self.cache.mkdir(parents=True, exist_ok=True)

    def load(self):
        return validate(read(self.path))

    def save(self, previous, new, undo=False):
        # A process lock around compare + atomic rename also protects CLI vs Studio edits.
        with (self.cache / "writer").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX)
            if self.load() != previous:
                raise ValueError("Project changed. Reload to continue")
            new = validate(dict(new), self.root)
            if not undo:
                ref = self.cache / (sha(self.path) + ".json")
                if not ref.exists():
                    write(ref, previous)
                new.update(parent=ref.name, can_undo=True)
            new.update(revision=previous["revision"] + 1)
            write(self.path, new)
            return new

    def edit(self, op, apply=False):
        p = self.load()
        if op.get("revision", p["revision"]) != p["revision"]:
            raise ValueError("Project changed. Reload to continue")
        undo = op["op"] == "undo"
        if undo:
            ref = p.get("parent", "")
            if not ref or Path(ref).name != ref or not (self.cache / ref).is_file():
                raise ValueError("No local undo history")
            before = read(self.cache / ref)
            r = dict(project=before, changes=list(changes(p, before)), conflicts=[])
        else:
            r = revise(p, op, self.root)
        if apply and not r["conflicts"] and (r["changes"] or undo):
            r["project"] = self.save(p, r["project"], undo)
        return r

    def proxy(self):
        p = self.load()
        validate(p, self.root)
        path = self.cache / (sha(self.path) + ".mp4")
        if not path.exists():
            render(p, self.root, path, proxy=True)
        return path
