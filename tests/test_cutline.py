from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
from threading import RLock
from types import SimpleNamespace
import unittest

import numpy as np

from cutline import compile_brief, mapping, revise, render
from cutline.media import align, ff, span
from cutline.project import Project, write
from cutline.server import Handler, request
from cutline.verify import verify, damaged, offset


class TestClocks(unittest.TestCase):
    def test_rational_sample_remainders(self):
        p = {"rate": "30000/1001"}
        lengths = [span(p, {"start": i, "length": 1}) for i in range(30000)]
        self.assertEqual(set(lengths), {1601, 1602})
        self.assertEqual(sum(lengths), 1001 * 48000)

    def test_sync_and_damaged_interior(self):
        x = np.random.default_rng(22).normal(0, 0.1, 96000)
        y = np.pad(x, (8377, 0))
        self.assertEqual(align(x, y)[0], 8377)
        self.assertEqual(offset(x[:4800], x + 1.7, 0)["correlation"], 1)
        with self.assertRaises(ValueError):
            align(np.zeros(96000), y)
        z = x.copy()
        z[48000:50880] = 0
        self.assertEqual(damaged(x, z), 48000)


class Camera(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.root = Path(cls.temp.name)
        ff(
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:r=25:d=4",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:amplitude=0.3:r=48000:seed=7:d=4",
            "-c:v",
            "libx264",
            "-c:a",
            "alac",
            cls.root / "cam.mp4",
        )
        cls.brief = dict(
            title="Review",
            sources={"cam": "cam.mp4"},
            transcripts={
                "cam": [
                    {"in": 0, "length": 25, "text": "First line"},
                    {"in": 25, "length": 25, "text": "First line"},
                ]
            },
            beats=[
                {"id": "open", "find": "first line"},
                {
                    "id": "show",
                    "takes": [
                        {"source": "cam", "in": 30, "length": 25, "text": "Take two"}
                    ],
                    "protect": ["demonstration"],
                },
                {
                    "id": "end",
                    "takes": [
                        {"source": "cam", "in": 60, "length": 25, "text": "End here"}
                    ],
                },
            ],
        )
        cls.p = compile_brief(cls.brief, cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.project = Project(self.root / "local.cut.json")
        write(self.project.path, self.p)

    def test_ripple_gate_and_undo(self):
        op = {"op": "trim", "id": "open.captions.0", "tail": 3, "revision": 0}
        for action in ["preview", "apply"]:
            result = request(self.project, "/api/" + action, op)
            self.assertTrue(result["conflicts"])
            self.assertEqual(self.project.load(), self.p)
        op["id"] = "end.picture"
        self.assertFalse(self.project.edit(op)["conflicts"])
        self.assertEqual(self.project.load(), self.p)
        self.project.edit(op, True)
        with self.assertRaises(ValueError):
            self.project.edit(op, True)
        resumed = Project(self.project.path)
        self.assertTrue(
            resumed.edit({"op": "remove", "id": "end.picture"}, True)["conflicts"]
        )
        self.assertEqual(
            resumed.edit({"op": "undo"}, True)["project"]["clips"], self.p["clips"]
        )

    def test_six_lanes_and_cover(self):
        brief = deepcopy(self.brief)
        brief["beats"][0].update(
            broll=[{"source": "cam", "in": 60, "length": 5}], graphic="Study"
        )
        for lane in ["ambience", "music"]:
            brief[lane] = {"source": "cam", "gain": 0.01}
        p = compile_brief(brief, self.root)
        self.assertIn(p["decisions"]["open"]["cut"], ["J", "L"])
        self.assertEqual(len(p["decisions"]["open"]["evidence"]), 2)
        self.assertEqual(len({x["track"] for x in p["clips"]}), 6)
        self.assertEqual(len(list(mapping(p))), len(p["clips"]))
        self.assertFalse(
            revise(p, {"op": "trim", "id": "end.picture", "head": 1}, self.root)[
                "conflicts"
            ]
        )

    def test_realign_and_grade(self):
        fix = revise(
            self.p,
            {"op": "realign", "id": "open.captions.0", "lines": ["First", "line"]},
            self.root,
        )
        self.assertFalse(fix["conflicts"])
        self.assertTrue(all("captions" in x["id"] for x in fix["changes"]))
        links = [m for m in mapping(fix["project"]) if "open.captions" in m["id"]]
        self.assertEqual(
            links[0]["dialogue_samples"][1], links[1]["dialogue_samples"][0]
        )
        grade = revise(
            self.p, {"op": "grade", "id": "open.picture", "grade": 0.1}, self.root
        )
        self.assertFalse(grade["conflicts"])
        reselect = revise(
            grade["project"],
            {"op": "revise", "id": "open.picture", "beat": self.brief["beats"][2]},
            self.root,
        )
        self.assertTrue(reselect["conflicts"])
        self.assertEqual(reselect["project"], grade["project"])

    def test_http(self):
        # Exercise the real HTTP parser, header checks, studio files and byte ranges without binding a socket.
        server = SimpleNamespace(server_port=8765, project=self.project, lock=RLock())

        def send(path, host="127.0.0.1:8765", headers=""):
            out = io.BytesIO()
            msg = f"GET {path} HTTP/1.0\r\nHost: {host}\r\n{headers}\r\n"
            sock = SimpleNamespace(
                makefile=lambda *a: io.BytesIO(msg.encode()), sendall=out.write
            )
            Handler(sock, ("127.0.0.1", 1), server)
            return out.getvalue()

        self.assertIn(b"<title>Cutline", send("/"))
        self.assertIn(b"403", send("/", host="foreign.example"))
        self.assertIn(b"404", send("/../edit.cut.json"))
        self.assertEqual(json.loads(send("/api/project").split(b"\r\n\r\n")[1]), self.p)
        proxy = self.project.proxy()
        chunk = send("/preview.mp4?rev=0", headers="Range: bytes=10-39\r\n")
        self.assertIn(b"206", chunk)
        self.assertEqual(chunk.split(b"\r\n\r\n")[1], proxy.read_bytes()[10:40])

    def test_master_and_identity(self):
        movie = render(self.p, self.root, self.root / "master.mov")
        report = verify(self.p, self.root, movie)
        self.assertTrue(report["ok"], report["errors"])
        bad = deepcopy(self.p)
        bad["sources"]["cam"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "identity"):
            render(bad, self.root, movie)
        with self.assertRaisesRegex(ValueError, "overwrite"):
            render(self.p, self.root, self.root / "cam.mp4")
