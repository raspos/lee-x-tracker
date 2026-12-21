from datetime import date
from unittest.mock import patch
import json
import os
import unittest

from check_poll_age import review
from refresh_polls import verified_release
from weekly_polls import read_polls


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(agency="리얼미터", start_date="2026-12-14", end_date="2026-12-18",
                        published_at="2026-12-21", approval="29.3", disapproval="68.9",
                        sample_size="2517", margin="2.0", response_rate="3.3",
                        source_url="https://www.news1.kr/politics/assembly/6393026")
        self.env = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_ACTOR="raspos",
                        GITHUB_REF="refs/heads/main", GITHUB_REPOSITORY="raspos/lee-x-tracker",
                        VERIFIED_ROWS=json.dumps([self.row]))

    def check(self):
        return verified_release("realmeter", None, date(2026, 12, 14), date(2026, 12, 21))

    def test_owner_and_public_source(self):
        with patch.dict(os.environ, self.env):
            self.assertEqual(self.check(), [self.row])
            for key, bad in (("GITHUB_ACTOR", "other"), ("GITHUB_REF", "refs/heads/other"),
                             ("VERIFIED_ROWS", json.dumps([dict(self.row, source_url="https://example.org")])),
                             ("VERIFIED_ROWS", json.dumps([self.row]*3))):
                with patch.dict(os.environ, {key:bad}), self.assertRaises(ValueError):
                    self.check()

    def test_no_fabricated_holiday_row(self):
        rows = [r for r in read_polls() if r['week_start'] <= '2026-12-14']
        self.assertNotIn("한국갤럽", review(rows, date(2027, 1, 2)))
        self.assertIn("한국갤럽", review(rows, date(2027, 1, 9)))
