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
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import archive_release as ar  # noqa: E402

PAGES = ["https://example.org/", "https://example.org/a", "https://example.org/b"]
NOW = 1_800_000_000  # the tests' clock; only sleeping moves it


class FakeConnection:
    """Answers each request from a script: an exception, or (status, JSON)."""

    def __init__(self, *answers):
        self.answers, self.sent, self.closed, self.slept = list(answers), [], 0, []

    def request(self, method, path, body, headers):
        self.sent.append(parse_qs(body or "").get("url", [path])[0])
        self.answer = self.answers.pop(0)
        if isinstance(self.answer, Exception):
            raise self.answer

    def getresponse(self):
        status, reply = self.answer
        return mock.Mock(status=status, read=lambda: json.dumps(reply).encode())

    def close(self):
        self.closed += 1

    def run(self, urls=PAGES, **options):
        out = io.StringIO()
        env = {"IA_ACCESS_KEY": "k", "IA_SECRET_KEY": "s", "GITHUB_ACTIONS": ""}
        with mock.patch.object(ar.http.client, "HTTPSConnection", return_value=self), \
                mock.patch.object(ar.time, "sleep", self.slept.append), \
                mock.patch.object(ar.time, "time", lambda: NOW + sum(self.slept)), \
                mock.patch.dict(os.environ, env), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            ar.archive_wayback(urls, 30, False, **options)
        return out.getvalue()


def accepted(job):
    return 200, {"job_id": job}


def stamp(minutes_ago):
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(NOW - 60 * minutes_ago))


def saved(*jobs, minutes_ago=0):
    return 200, [{"job_id": j, "status": "success", "timestamp": stamp(minutes_ago)} for j in jobs]


def index(*stamps):
    return 200, [["timestamp"], *([s] for s in stamps)] if stamps else []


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
            self.assertEqual(wayback.call_args.args[-1], ar.WAYBACK_MAX_AGE_RETRY)
            ar.main([])
            self.assertTrue(heritage.called)
            self.assertEqual(wayback.call_args.args[-1], ar.WAYBACK_MAX_AGE)

    def test_one_failing_page_does_not_hold_up_the_rest(self):
        fake = FakeConnection((503, {}), accepted("2"), accepted("3"), (503, {}), saved("2", "3"))
        out = fake.run()
        self.assertEqual(fake.sent[:4], [*PAGES, PAGES[0]])  # one more try, after the others
        self.assertIn("not accepted https://example.org/: HTTP 503", out)
        self.assertIn("2 of 3 pages saved", out)

        fake = FakeConnection((503, {}), accepted("2"), accepted("3"), accepted("1"), saved("1", "2", "3"))
        self.assertIn("3 of 3 pages saved", fake.run())

    def test_failed_and_unfinished_captures_are_reported(self):
        failed = {"job_id": "1", "status": "error", "message": "cannot fetch"}
        pending = {"job_id": "2", "status": "pending"}
        answers = [(200, [failed, pending]), index()] * ar.WAYBACK_POLLS
        fake = FakeConnection(accepted("1"), accepted("2"), *answers)
        out = fake.run(PAGES[:2])
        self.assertEqual(fake.answers, [])
        self.assertIn("not confirmed https://example.org/: cannot fetch", out)
        self.assertIn("not confirmed https://example.org/a: no result yet", out)
        self.assertIn("0 of 2 pages saved", out)

    def test_an_earlier_copy_is_not_this_run_s(self):
        # Both pages were saved earlier that day, and the status repeats that result.
        # The index lists a new copy of the first page on the second look, none of the other.
        old, new = saved("1", "2", minutes_ago=600), stamp(0)
        answers = [old, index(), index(), old, index(new), index()]
        answers += [saved("2", minutes_ago=600), index()] * (ar.WAYBACK_POLLS - 2)
        fake = FakeConnection(accepted("1"), accepted("2"), *answers)
        out = fake.run(PAGES[:2])
        self.assertIn(f"saved https://example.org/ ({new})", out)
        self.assertIn(f"not confirmed https://example.org/a: the status still shows the copy from {stamp(600)}", out)
        self.assertIn("1 of 2 pages saved", out)
        self.assertEqual(fake.answers, [])
        query = urlencode({"url": PAGES[1], "from": stamp(1), "fl": "timestamp", "output": "json"})
        self.assertEqual(fake.sent[4], f"/cdx/search/cdx?{query}")

    def test_a_block_while_checking_only_skips_that_check(self):
        old = saved("1", minutes_ago=600)
        fake = FakeConnection(accepted("1"), (429, {}), old, TimeoutError("timed out"), old, index(stamp(0)))
        self.assertIn("1 of 1 pages saved", fake.run(PAGES[:1]))

        # An index that never answers must not hide the pages the status confirmed.
        mixed = 200, old[1] + saved("2", "3")[1]
        rest = [TimeoutError("timed out"), old] * (ar.WAYBACK_POLLS - 1) + [TimeoutError("timed out")]
        out = FakeConnection(*[accepted(j) for j in "123"], mixed, *rest).run()
        self.assertIn("2 of 3 pages saved", out)
        self.assertIn("not confirmed https://example.org/: the status still shows", out)

    def test_only_a_retry_counts_a_copy_from_the_machine_before_it(self):
        earlier = saved("1", minutes_ago=10)
        out = FakeConnection(accepted("1"), *[earlier, index()] * ar.WAYBACK_POLLS).run(PAGES[:1])
        self.assertIn("0 of 1 pages saved", out)
        out = FakeConnection(accepted("1"), earlier).run(PAGES[:1], max_age=ar.WAYBACK_MAX_AGE_RETRY)
        self.assertIn("1 of 1 pages saved", out)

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
