import copy
import unittest
from datetime import datetime, timedelta
from sync_x import merge, KST, HANDLE

ID = "2132708666348634565"
PREVIOUS = "2132708666348634564"
NOW = datetime(2026, 12, 16, tzinfo=KST)


def row(pid=ID):
    return {"id": pid, "edit_ids": [pid], "url": "https://x.com/Jaemyung_Lee/status/" + pid,
            "kind": "unknown", "text": "검증한 본문만 씁니다. 카드와 타인의 인용은 별도입니다.",
            "verification": "crosschecked_with_embed"}


def baseline():
    return {"last_success": "2026-11-05T10:00:00+09:00", "posts": [
        dict(id="2118245757576937652", latest_id="2118245757576937653",
             edit_ids=["2118245757576937652", "2118245757576937653"],
             kind="original", analysis={"keep": True}, metrics={"likes": 2},
             created_at="2026-11-05T16:35:18+09:00")],
        "counts": {"total": 1, "analysis_eligible": 1, "analyzed": 1}}


def feed(*items):
    return dict(version=1, handle=HANDLE, checked_at=NOW.isoformat(),
                pending=4, status="partial", warnings=["보류"], posts=list(items))


class MergeTests(unittest.TestCase):
    def test_idempotent_and_legacy_untouched(self):
        db = baseline()
        payload = feed(row(), row(), row(db["posts"][0]["latest_id"]))
        result = merge(db, payload, NOW)
        self.assertEqual(result, merge(result, payload, NOW))
        self.assertEqual(result["counts"], dict(total=2, analysis_eligible=2, analyzed=1))
        self.assertEqual(result["posts"][1], db["posts"][0])
        self.assertEqual(result["last_success"], db["last_success"])
        self.assertEqual(result["supplemental"]["pending"], 4)
        new = result["posts"][0]
        self.assertEqual(new["created_at"], "2026-12-15T14:25:44.525+09:00")
        self.assertTrue(all(v is None for v in new["metrics"].values()))
        self.assertIsNone(new["analysis"])
        self.assertIsNone(new["metrics_at"])
        self.assertEqual(new["kind"], "unknown")

    def test_alias_and_observed_metrics(self):
        item = dict(row(), edit_ids=[PREVIOUS, ID], metrics={"likes": 0, "views": 34},
                    metrics_at=NOW.isoformat())
        db = merge(baseline(), feed(item, row(PREVIOUS)), NOW)
        p = db["posts"][0]
        self.assertEqual(p["latest_id"], ID)
        self.assertEqual(p["id"], PREVIOUS)
        self.assertEqual(db["counts"]["total"], 2)
        self.assertEqual(p["metrics"]["likes"], 0)
        self.assertIsNone(p["metrics"]["replies"])
        again = merge(db, feed(row()), NOW)
        self.assertEqual(again["posts"], db["posts"])

    def test_reject_untrusted_or_older_batches_without_data_loss(self):
        db = merge(baseline(), feed(row()), NOW)
        original = copy.deepcopy(db)
        for bad in [feed(), dict(feed(row()), handle="other"), feed(dict(row(), id=int(ID))),
                    feed(dict(row(), metrics={"likes": -1}, metrics_at=NOW.isoformat())),
                    feed(dict(row(), url="https://other.example/")),
                    feed(dict(row(), verification="candidate")), feed(dict(row(), kind="repost")),
                    dict(feed(row()), checked_at=(NOW - timedelta(hours=1)).isoformat())]:
            with self.assertRaises(ValueError):
                merge(db, bad, NOW)
            self.assertEqual(db, original)

    def test_later_verified_edit_updates_one_supplemental_post(self):
        first_id = str(int(PREVIOUS) - (90_000 << 22))
        first = dict(row(first_id), metrics={"views": 23}, metrics_at=NOW.isoformat())
        db = merge(baseline(), feed(first), NOW)
        db["posts"][0]["analysis"] = {"old": True}
        db["counts"]["analyzed"] += 1
        before = copy.deepcopy(db)
        middle = dict(row(PREVIOUS), edit_ids=[first_id, PREVIOUS], text="첫 수정본")
        last = dict(row(), edit_ids=[PREVIOUS, ID], text="최신 수정본", kind="reply")
        batch = dict(feed(last, first, middle), checked_at=(NOW + timedelta(minutes=1)).isoformat())
        result = merge(db, batch, NOW + timedelta(minutes=1))
        self.assertEqual(db, before)
        self.assertEqual(len(result["posts"]), 2)
        self.assertEqual(result["supplemental"]["added"], 0)
        self.assertEqual(result["supplemental"]["last_added_at"], db["supplemental"]["last_added_at"])
        latest = result["posts"][0]
        self.assertEqual(latest["id"], first_id)
        self.assertEqual(latest["latest_id"], ID)
        self.assertEqual(latest["edit_ids"], [first_id, PREVIOUS, ID])
        self.assertEqual(latest["created_at"], before["posts"][0]["created_at"])
        self.assertNotEqual(latest["latest_created_at"], latest["created_at"])
        self.assertEqual(latest["url"], last["url"])
        self.assertEqual(latest["text"], last["text"])
        self.assertEqual(latest["kind"], "reply")
        self.assertIsNone(latest["analysis"])
        self.assertEqual(result["counts"]["analyzed"], 1)
        self.assertIsNone(latest["metrics"]["views"])
        self.assertEqual(result, merge(result, batch, NOW + timedelta(minutes=1)))
        self.assertEqual(result["posts"], merge(result, dict(batch, posts=[first, middle]),
                                                NOW + timedelta(minutes=1))["posts"])

    def test_edit_chain_never_replaces_legacy_api_post(self):
        db = baseline()
        original = copy.deepcopy(db)
        second = dict(row(PREVIOUS), edit_ids=[db["posts"][0]["latest_id"], PREVIOUS])
        last = dict(row(), edit_ids=[PREVIOUS, ID])
        payload = feed(row(), row(PREVIOUS), last, second)
        result = merge(db, payload, NOW)
        self.assertEqual(result["posts"], original["posts"])
        self.assertEqual(result["counts"], original["counts"])
        self.assertEqual(result["supplemental"]["total"], 0)
        self.assertEqual(result, merge(result, payload, NOW))

    def test_inconsistent_alias_link_cannot_overwrite_two_posts(self):
        db = merge(baseline(), feed(row(PREVIOUS)), NOW)
        original = copy.deepcopy(db)
        conflict = dict(row(), edit_ids=[db["posts"][1]["latest_id"], PREVIOUS, ID])
        with self.assertRaisesRegex(ValueError, "cross-post alias conflict"):
            merge(db, feed(conflict), NOW)
        self.assertEqual(db, original)

    def test_stale_or_failure_preserves_prior_posts(self):
        db = merge(baseline(), feed(row(PREVIOUS)), NOW)
        update = dict(row(), edit_ids=[PREVIOUS, ID], text="수정된 글")
        unrelated = row(str(int(PREVIOUS) - 1))
        for state, clock in [("failed", NOW), ("stale", NOW + timedelta(days=3))]:
            batch = dict(feed(update, unrelated), status="failed" if state == "failed" else "ok")
            result = merge(db, batch, clock)
            self.assertEqual(result["posts"], db["posts"])
            self.assertEqual(result["counts"], db["counts"])
            self.assertEqual(result["supplemental"]["status"], state)
