"""Regression tests for scripts/archive_release.py: how it submits pages to the
Wayback Machine. Standard library only; nothing is sent.

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import archive_release as ar  # noqa: E402

PAGES = ["https://example.org/", "https://example.org/a", "https://example.org/b"]


class FakeConnection:
    """Answers each request from a script: an exception, or (status, JSON)."""

    def __init__(self, *answers):
        self.answers, self.sent, self.closed, self.slept = list(answers), [], 0, []

    def request(self, method, path, body, headers):
        self.sent.append(parse_qs(body).get("url", [path])[0])
        self.answer = self.answers.pop(0)
        if isinstance(self.answer, Exception):
            raise self.answer

    def getresponse(self):
        status, reply = self.answer
        return mock.Mock(status=status, read=lambda: json.dumps(reply).encode())

    def close(self):
        self.closed += 1

    def run(self, urls=PAGES):
        out = io.StringIO()
        env = {"IA_ACCESS_KEY": "k", "IA_SECRET_KEY": "s", "GITHUB_ACTIONS": ""}
        with mock.patch.object(ar.http.client, "HTTPSConnection", return_value=self), \
                mock.patch.object(ar.time, "sleep", self.slept.append), \
                mock.patch.dict(os.environ, env), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            ar.archive_wayback(urls, 30, False)
        return out.getvalue()


def accepted(job):
    return 200, {"job_id": job}


def saved(*jobs):
    return 200, [{"job_id": j, "status": "success", "timestamp": "20261215000000"} for j in jobs]


class WaybackTests(unittest.TestCase):
    def test_block_waits_then_resumes_at_the_same_page(self):
        for block in (ConnectionRefusedError(111, "refused"), TimeoutError("timed out"), (429, {})):
            with self.subTest(block=block):
                fake = FakeConnection(
                    accepted("1"), block, accepted("2"), accepted("3"), saved("1", "2", "3")
                )
                self.assertIn("3 of 3 pages saved", fake.run())
                self.assertEqual(fake.sent[:4], [PAGES[0], PAGES[1], PAGES[1], PAGES[2]])
                pace = ar.WAYBACK_DELAY_SECONDS
                self.assertEqual(
                    fake.slept,
                    [pace, ar.WAYBACK_COOLDOWN, pace, pace, ar.WAYBACK_POLL_SECONDS],
                )
                self.assertEqual(fake.closed, 2)  # after the block, and at the end

    def test_a_second_block_names_the_pages_and_asks_for_a_new_machine(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "output"
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
                fake = FakeConnection(accepted("1"), *[TimeoutError("timed out")] * 2)
                self.assertIn("not submitted: " + " ".join(PAGES[1:]), fake.run())
                self.assertEqual(fake.slept, [ar.WAYBACK_DELAY_SECONDS, ar.WAYBACK_COOLDOWN])
                self.assertEqual(output.read_text(encoding="utf-8"), "blocked=true\n")

                output.unlink()
                FakeConnection(*[accepted(j) for j in "123"], saved("1", "2", "3")).run()
                self.assertFalse(output.exists())

    def test_wayback_only_skips_software_heritage(self):
        with mock.patch.object(ar, "archive_software_heritage") as heritage, \
                mock.patch.object(ar, "archive_wayback") as wayback, \
                contextlib.redirect_stdout(io.StringIO()):
            ar.main(["--wayback-only"])
            self.assertEqual((heritage.called, wayback.called), (False, True))
            ar.main([])
            self.assertTrue(heritage.called)

    def test_one_failing_page_does_not_hold_up_the_rest(self):
        fake = FakeConnection((500, {}), accepted("2"), accepted("3"), saved("2", "3"))
        out = fake.run()
        self.assertIn("not accepted https://example.org/: HTTP 500", out)
        self.assertIn("2 of 3 pages saved", out)

    def test_failed_and_unfinished_captures_are_reported(self):
        failed = {"job_id": "1", "status": "error", "message": "cannot fetch"}
        pending = {"job_id": "2", "status": "pending"}
        answers = [(200, [failed, pending])] + [(200, [pending])] * (ar.WAYBACK_POLLS - 1)
        out = FakeConnection(accepted("1"), accepted("2"), *answers).run(PAGES[:2])
        self.assertIn("not saved https://example.org/: cannot fetch", out)
        self.assertIn("accepted but not confirmed: https://example.org/a", out)

    def test_bad_keys_stop_at_once(self):
        fake = FakeConnection((401, {}))
        self.assertIn("check IA_ACCESS_KEY", fake.run())
        self.assertEqual((len(fake.sent), fake.slept), (1, []))

    def test_an_unexpected_error_never_fails_the_build_or_prints_the_keys(self):
        out = io.StringIO()
        error = ValueError("Invalid header value b'LOW k:s'")
        with mock.patch.object(ar, "archive_software_heritage"), \
                mock.patch.object(ar, "archive_wayback", side_effect=error), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(ar.main([]), 0)
        self.assertIn("Wayback Machine not archived: ValueError", out.getvalue())
        self.assertNotIn("LOW", out.getvalue())


if __name__ == "__main__":
    unittest.main()
