import copy
import json
import unittest
from datetime import datetime
from review_x import DASHBOARD, KST, MODEL, apply, check, counts, pending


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

    def test_accepts_short_comment_but_skips_link_and_media_only(self):
        for text in ["네", "약속한 건 꼭 합니다! https://t.co/abc", "4년만에 실행중", "함께 보세요! video.mp4"]:
            self.post["text"] = text
            self.assertIn(self.post["id"], pending(self.db))
        for text in ["https://t.co/xyz", "https://t.co/a\nhttps://t.co/b",
                     "&lt;1111.mp4&gt;\nhttps://youtu.be/test", "photo.jpg", "pic.twitter.com/abc"]:
            self.post["text"] = text
            self.assertFalse(pending(self.db))
            self.assertEqual(counts(self.db["posts"])["analysis_eligible"], 1)

    def test_nontext_declared_ineligible_even_with_caption_metadata(self):
        self.post["content_kind"] = "media_only"
        self.assertFalse(pending(self.db))
        with self.assertRaises(ValueError):
            apply(self.db, {self.post["id"]: self.draft}, self.now)
        self.post["analysis"] = self.draft
        self.db["counts"] = counts(self.db["posts"])
        with self.assertRaises(ValueError):
            check(self.db)
