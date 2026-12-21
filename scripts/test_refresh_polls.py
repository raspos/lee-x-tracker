import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from refresh_polls import LEDGER, KST, PublicSource, refresh
from weekly_polls import read_polls, update


class TestRefresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = Path(tmp.name) / LEDGER.name
        self.data = self.ledger.with_name("dashboard.json")
        with LEDGER.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.latest = next(p for p in rows if p["agency"] == "한국갤럽" and p["start_date"] == "2026-12-15")
        with self.ledger.open("w", newline="", encoding="utf-8") as f:
            out = csv.DictWriter(f, fieldnames=self.latest.keys())
            out.writeheader()
            out.writerows(p for p in rows if p["start_date"] < "2026-12-14")
        self.data.write_text(json.dumps(update({"polls": [], "posts": []}, read_polls(self.ledger))), encoding="utf-8")

    def run_case(self, *rows, day=21, apply=True):
        return refresh("gallup", None, datetime(2026, 12, day, tzinfo=KST),
                       self.ledger, self.data, apply, loader=lambda *_: list(rows))

    def snapshot(self):
        return self.data.read_bytes(), self.ledger.read_bytes()

    def test_published_no_change_or_duplicate(self):
        old = self.snapshot()
        self.assertEqual(self.run_case()[0], [])
        self.assertEqual(self.run_case(self.latest, apply=False)[0], [self.latest])
        self.assertEqual(old, self.snapshot())
        self.assertEqual(self.run_case(self.latest)[0], [self.latest])
        once = self.snapshot()
        self.assertTrue(once[1].startswith(old[1]))
        self.assertEqual(self.run_case(self.latest)[0], [])
        self.assertEqual(once, self.snapshot())

    def test_conflict_and_unreleased_preserve_history(self):
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.run_case(self.latest, day=17)
        with self.assertRaises(ValueError):
            self.run_case(self.latest, self.latest)
        self.assertEqual(before, self.snapshot())
        self.run_case(self.latest)
        after = self.snapshot()
        for field, value in [("approval", "30"), ("agency", "리얼미터"), ("sample_size", "0"),
                             ("response_rate", "N/A"), ("margin", "0"), ("source_url", "https://other.example/")]:
            with self.assertRaises(ValueError):
                self.run_case(dict(self.latest, **{field: value}))
            self.assertEqual(after, self.snapshot())

    def test_unsafe_urls_never_requested(self):
        for url in ["http://www.gallup.co.kr/gallupdb/report.asp", "https://www.gallup.co.kr/private",
                    "https://www.asiae.co.kr/article/2026121905061332215", "https://example.com/"]:
            with self.assertRaises(ValueError):
                PublicSource()(url)
