"""Offline checks for the local collector. No remote commands or source requests."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import refresh_polls
import verify_local_polls as local


COMMIT = "a" * 40
ROW = dict(agency="한국갤럽", start_date="2026-12-15", end_date="2026-12-17",
           published_at="2026-12-18", approval="31", disapproval="61", sample_size="1004",
           response_rate="12.0", margin="3.1",
           source_url="https://www.gallup.co.kr/gallupdb/reportContent.asp?seqNo=1677")


class LocalPollVerification(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.files = {"data/weekly_polls.csv": b"sample ledger", "data/dashboard.json": b"sample dashboard"}
        self.paths = []
        read = Path.read_bytes

        def mock_workflow(path):
            if path == local.ROOT / local.WORKFLOW:
                return b"      verified_rows:\n"
            return read(path)

        with_reads = patch.object(Path, "read_bytes", mock_workflow)
        with_reads.start()
        self.addCleanup(with_reads.stop)
        self.blobs = {key: local.blob_id((local.ROOT / key).read_bytes()) for key in local.CODE}
        self.blobs.update({key: local.blob_id(data) for key, data in self.files.items()})
        self.head = COMMIT
        self.rows = [ROW]
        for mock in (patch.object(local, "gh", self.github), patch.object(refresh_polls, "refresh", self.refresh)):
            mock.start()
            self.addCleanup(mock.stop)

    def github(self, *args):
        self.calls.append(args)
        if args[0] == "workflow":
            return b""
        self.assertEqual(args[0], "api")
        endpoint = args[1]
        prefix = "repos/raspos/lee-x-tracker/"
        if endpoint == prefix + "git/ref/heads/main":
            return json.dumps({"object": {"sha": self.head}}).encode()
        if endpoint == prefix + "git/trees/" + COMMIT + "?recursive=1":
            return json.dumps({"truncated": False, "tree": [
                {"path": name, "sha": value, "type": "blob", "mode": "100644"}
                for name, value in self.blobs.items()]}).encode()
        for name, data in self.files.items():
            if endpoint == prefix + "contents/" + name + "?ref=" + COMMIT:
                return data
        self.fail("unexpected API endpoint")

    def refresh(self, agency, fetch, now, *, ledger, data, apply):
        self.assertFalse(apply)
        self.assertEqual(agency, "gallup")
        self.assertIsInstance(fetch, refresh_polls.PublicSource)
        for path in (ledger, data):
            self.assertNotEqual(path.parent, local.ROOT / "data")
            self.assertEqual(path.read_bytes(), self.files["data/" + path.name])
            self.paths.append(path)
        return self.rows, [ROW]

    def run_local(self, dispatch=False):
        output = io.StringIO()
        with redirect_stdout(output):
            local.run("gallup", dispatch)
        self.assertNotIn("source_url", output.getvalue())
        self.assertEqual(len(self.paths), 2)
        self.assertFalse(any(path.exists() for path in self.paths))
        return json.loads(output.getvalue())

    def dispatched(self):
        return [args for args in self.calls if args[0] == "workflow"]

    def test_default_dry_run(self):
        self.assertFalse(self.run_local()["dispatch_requested"])
        self.assertEqual(self.dispatched(), [])

    def test_only_one_explicit_submission(self):
        self.assertTrue(self.run_local(True)["dispatch_requested"])
        call, = self.dispatched()
        self.assertEqual(call[:-1], ("workflow", "run", "weekly-polls.yml", "--repo",
                                    local.REPO, "--ref", "main", "-f", "agency=gallup", "-f"))
        self.assertEqual(json.loads(call[-1].removeprefix("verified_rows=")), [ROW])

    def test_previously_recorded_release(self):
        self.rows = []
        self.assertFalse(self.run_local(True)["dispatch_requested"])
        self.assertEqual(self.dispatched(), [])

    def test_no_dispatch_on_drift_or_source_block(self):
        for failure in (HTTPError("https://example.invalid", 429, "blocked", {}, None),
                        ValueError("automated access disallowed")):
            with patch.object(refresh_polls, "refresh", side_effect=failure) as check:
                with self.assertRaises(type(failure)):
                    self.run_local(True)
                check.assert_called_once()
        with patch.object(local, "read_main", side_effect=[COMMIT, "f" * 40]):
            with self.assertRaises(ValueError):
                self.run_local(True)
        self.assertEqual(self.dispatched(), [])

    def test_invalid_input_rejected(self):
        for self.rows in ([ROW] * 3, [dict(ROW, extra="unwanted")], [dict(ROW, agency="리얼미터")],
                          [dict(ROW, source_url="https://example.invalid/")]):
            with self.assertRaises(ValueError):
                self.run_local(True)
        self.assertEqual(self.dispatched(), [])

    def test_mismatch_stops_before_collector(self):
        for key in ("scripts/weekly_polls.py", "data/weekly_polls.csv", "data/dashboard.json"):
            with patch.dict(self.blobs, {key: "0" * 40}), self.assertRaises(ValueError):
                self.run_local(True)
        self.assertFalse(self.paths)
        self.assertEqual(self.dispatched(), [])
