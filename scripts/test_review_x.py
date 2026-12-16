import copy
import json
import unittest
from datetime import datetime
from review_x import DASHBOARD, KST, MODEL, apply, check, pending


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.db = json.loads(DASHBOARD.read_text(encoding="utf-8"))
        self.post = next(p for p in self.db["posts"] if (p.get("analysis") or {}).get("model") == MODEL)
        self.legacy = next(p for p in self.db["posts"] if p["analysis"] and p["analysis"]["model"] != MODEL)
        self.repost = next(p for p in self.db["posts"] if p["kind"] == "repost")
        self.draft = dict(self.post["analysis"])
        for k in ["model", "prompt_version", "analyzed_at"]:
            self.draft.pop(k)
        self.post["analysis"] = None
        self.db["posts"] = [self.post, self.legacy, self.repost]
        self.db["counts"] = {"total": 3, "analysis_eligible": 2, "analyzed": 1}
        self.now = datetime.now(KST)

    def test_preserves_old_reviews_and_usage(self):
        self.assertEqual(list(pending(self.db)), [self.post["id"]])
        result = apply(self.db, {self.post["id"]: self.draft}, self.now)
        self.assertEqual(check(result)["analyzed"], 2)
        self.assertEqual(result["usage"], self.db["usage"])
        self.assertEqual(result["posts"][1:], self.db["posts"][1:])
        with self.assertRaises(ValueError):
            apply(result, {self.post["id"]: self.draft}, self.now)

    def test_refuse_stale_or_ineligible(self):
        for target in [self.repost, self.legacy, {**self.post, "id": "unknown"}]:
            with self.assertRaises(ValueError):
                apply(self.db, {target["id"]: self.draft}, self.now)
        for field in ["latest_id", "text"]:
            item = copy.deepcopy(self.db)
            item["posts"][0][field] += "1"
            with self.assertRaises(ValueError):
                apply(item, {self.post["id"]: self.draft}, self.now)

    def test_reject_unfounded_scores_and_bad_categories(self):
        for change in [dict(score=True), dict(score=6), dict(reason=""),
                       dict(score=5, evidence=[]), dict(evidence=["본문에 없는 가짜 인용 구절"])]:
            bad = copy.deepcopy(self.draft)
            bad["scores"]["praise"].update(change)
            with self.assertRaises(ValueError):
                apply(self.db, {self.post["id"]: bad}, self.now)
        for change in [dict(topics=["미분류 주제"]), dict(target=""),
                       dict(secondary_purposes=[self.draft["purpose"]])]:
            with self.assertRaises(ValueError):
                apply(self.db, {self.post["id"]: {**self.draft, **change}}, self.now)

    def test_pending_skips_hidden_text(self):
        self.post["text_review_needed"] = True
        self.assertFalse(pending(self.db))
        self.post["text_review_needed"] = False
        self.post["text"] = " "
        self.assertFalse(pending(self.db))
