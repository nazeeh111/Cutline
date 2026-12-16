import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import opentimelineio as otio

from cutline.interchange import export_otio, reconcile


def fixture():
    p = {
        "version": 1,
        "title": "Outside edit",
        "rate": "30000/1001",
        "sample_rate": 48000,
        "width": 1280,
        "height": 720,
        "clips": [],
        "sources": {
            "vid": {"path": "cam.mp4", "sha256": "3" * 64, "frames": 210, "samples": 340000},
            "mic": {"path": "speech.wav", "sha256": "2" * 64, "frames": 0, "samples": 340000},
        },
    }
    for i, name in enumerate(("quote", "answer")):
        for kind, src in (("picture", "vid"), ("dialogue", "mic"), ("captions", None)):
            clip = {
                "id": f"{name}.{kind}",
                "track": kind,
                "group": name,
                "start": 55 * i,
                "length": 50,
                "source": src,
                "locks": ["quote"] if not i else [],
            }
            clip["in"] = {"picture": 10 + 60 * i, "dialogue": 12003 + 100000 * i, "captions": 0}[
                kind
            ]
            if src is None:
                clip["text"] = name
            p["clips"].append(clip)
    return p


class Exchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.p = fixture()
        self.a = root / "before.otio"
        self.b = root / "edited.otio"
        self.base = self.a.with_suffix(".base.json")
        export_otio(self.p, self.a)
        self.timeline = otio.adapters.read_from_file(str(self.a))

    def merge(self, local=None):
        otio.adapters.write_to_file(self.timeline, str(self.b))
        return reconcile(local or self.p, self.base, self.b)

    def test_exact_samples_and_rate(self):
        audio = self.timeline.tracks[1][2].source_range
        self.assertEqual(audio.start_time.value, 112003)
        self.assertEqual(audio.start_time.rate, 48000)
        self.assertEqual(audio.duration.value, 50)
        self.assertEqual(audio.duration.rate, 30000 / 1001)
        self.assertEqual(self.merge(), {"project": self.p, "warnings": [], "conflicts": []})

    def test_three_way(self):
        local = deepcopy(self.p)
        local["clips"][3]["grade"] = 0.2
        external = self.timeline.tracks[0][2]
        external.source_range = otio.opentime.TimeRange(
            otio.opentime.RationalTime(72, 30000 / 1001), external.duration()
        )
        merged = self.merge(local)
        self.assertFalse(merged["conflicts"])
        self.assertEqual(merged["project"]["clips"][3]["in"], 72)
        self.assertEqual(merged["project"]["clips"][3]["grade"], 0.2)
        self.assertEqual(local["clips"][3]["in"], 70)
        local["clips"][3]["in"] = 71
        self.assertTrue(self.merge(local)["conflicts"])
        local["clips"][3]["in"] = 70
        local["sources"]["vid"]["sha256"] = "4" * 64
        self.assertTrue(self.merge(local)["conflicts"])

    def test_delete_vs_source_replacement(self):
        # Delete the last dialogue clip and its preceding gap. The source
        # replacement lines up perfectly, leaving all clip frames unchanged.
        del self.timeline.tracks[1][1:]
        self.assertFalse(self.merge()["conflicts"])
        local = deepcopy(self.p)
        local["sources"]["mic"]["sha256"] = "8" * 64
        result = self.merge(local)
        self.assertIn("original media replaced locally", result["conflicts"][0])
        self.assertEqual(result["project"], local)

    def test_unknown_metadata_roundtrip(self):
        old = self.timeline
        for item in (
            old,
            old.tracks,
            old.tracks[0],
            old.tracks[0][1],
            old.tracks[0][2],
            old.tracks[0][2].media_reference,
        ):
            item.metadata["vendor"] = {"nested": [1, "blue", True]}
        first = self.merge()
        self.assertFalse(first["conflicts"])
        export_otio(first["project"], self.a)
        self.timeline = otio.adapters.read_from_file(str(self.a))
        t = self.timeline
        for item in (
            t,
            t.tracks,
            t.tracks[0],
            t.tracks[0][1],
            t.tracks[0][2],
            t.tracks[0][2].media_reference,
        ):
            self.assertEqual(list(item.metadata["vendor"]["nested"]), [1, "blue", True])
        self.assertEqual(self.merge(first["project"])["project"], first["project"])

    def test_locks_atomicity_and_ripple(self):
        first = self.timeline.tracks[0][0]
        first.source_range = otio.opentime.TimeRange(
            first.source_range.start_time, otio.opentime.RationalTime(48, 30000 / 1001)
        )
        self.timeline.metadata["vendor"] = "new"
        result = self.merge()
        self.assertIn("protected", result["conflicts"][0])
        self.assertEqual(result["project"], self.p)

    def test_unsupported_effect(self):
        self.timeline.tracks[1][2].effects.append(otio.schema.Effect(effect_name="VendorLimiter"))
        result = self.merge()
        self.assertTrue(result["conflicts"])
        self.assertIn("VendorLimiter", result["warnings"][0])

    def test_relinked_media_and_stale_base(self):
        ref = self.timeline.tracks[0][2].media_reference
        ref.target_url = "wrong.mov"
        self.assertTrue(self.merge()["conflicts"])
        ref.target_url = "cam.mp4"
        self.base.write_text(json.dumps({**self.p, "title": "Unrelated"}))
        self.assertTrue(self.merge()["conflicts"])

    def test_missing_ids_and_off_grid(self):
        item = self.timeline.tracks[0][2]
        item.source_range = otio.opentime.TimeRange(
            otio.opentime.RationalTime(70.2, 30000 / 1001), item.duration()
        )
        self.assertTrue(self.merge()["conflicts"])
        del item.metadata["org.cutline"]
        self.assertTrue(self.merge()["conflicts"])

    def test_captions_cannot_create_speech(self):
        self.timeline.tracks[2][2].media_reference.parameters["text"] = "Something else"
        self.assertTrue(self.merge()["conflicts"])
