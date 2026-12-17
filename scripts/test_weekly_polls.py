import copy
import json
import unittest
from datetime import date, timedelta

from weekly_polls import DATA, SOURCES, attach_approval, read_polls, update
from test_sync_x import NOW, baseline, feed, row
from sync_x import merge


class WeeklyPollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read_polls()

    def test_ledger_matches_dashboard_and_has_unique_weeks(self):
        db = json.loads(DATA.read_bytes())
        self.assertEqual(db, update(db, self.rows))
        keys = {(p["agency"], p["week_start"]) for p in db["polls"]}
        self.assertEqual(len(keys), len(db["polls"]))
        for agency in SOURCES:
            for i in range(10):
                monday = date(2026, 10, 5) + timedelta(weeks=i)
                self.assertIn((agency, monday.isoformat()), keys)

    def test_verified_period_overrides_an_estimate_without_duplicate(self):
        record = next(r for r in self.rows if r["agency"] == "리얼미터" and r["week_start"] == "2026-10-05")
        old = dict(record, start_date="2026-10-05", end_date="2026-10-09", period_estimated=1)
        result = update({"posts": [], "polls": [old]}, [record])
        self.assertEqual(result["polls"], [record])
        self.assertEqual((record["start_date"], record["end_date"]), ("2026-10-06", "2026-10-08"))
        with self.assertRaises(ValueError):
            update(result, [dict(record, approval=0)])

    def test_same_day_unknown_time_never_leaks_future_result(self):
        posts = [{"created_at": stamp + "+09:00", "approval": {}} for stamp in
                 ("2026-12-11T23:59:59", "2026-12-12T00:00:00", "2026-12-14T05:59:59", "2026-12-14T06:00:00")]
        original = copy.deepcopy(posts)
        linked = attach_approval(posts, self.rows)
        self.assertEqual(posts, original)
        self.assertEqual([p["approval"]["한국갤럽"] for p in linked], [40, 35, 35, 35])
        self.assertEqual([p["approval"]["리얼미터"] for p in linked], [35.3, 35.3, 35.3, 33.2])
        self.assertEqual(attach_approval(linked, self.rows), linked)

    def test_new_feed_and_repeat_sync(self):
        db = dict(baseline(), polls=self.rows)
        synced = merge(db, feed(row()), NOW)
        self.assertEqual(synced["posts"][0]["approval"], {"한국갤럽": 35, "리얼미터": 33.2})
        self.assertEqual(merge(synced, feed(row()), NOW), synced)
        self.assertEqual(synced["polls"], db["polls"])
        self.assertEqual(synced["posts"][1]["analysis"], {"keep": True})


if __name__ == "__main__":
    unittest.main()
