#!/usr/bin/env python3
"""Submit the repository and site to public archives, so releases outlive this host.

A signed release is authentic wherever it is found, but only if a copy can still
be found. That needs archives that do not depend on this GitHub account
continuing to exist, and archives only help if they are refreshed -- a snapshot
of a retired release is worse than useless, because it looks current.

Two archives, with different requirements:

  Software Heritage  Archives the full git history, permanently. Anonymous
                     submissions are accepted (rate limit 10/hour), so this
                     needs no credentials and always runs.

  Wayback Machine    Archives the rendered pages. Save Page Now REFUSES
                     anonymous requests (HTTP 500 even from a real browser), so
                     it needs archive.org S3-style keys. Set IA_ACCESS_KEY and
                     IA_SECRET_KEY to enable it; without them this step is
                     skipped with a note rather than failing. It also blocks
                     busy addresses, and CI runners share theirs, so a blocked
                     run reports blocked=true and archive-release.yml tries
                     again on a new machine.

archive.today is deliberately not attempted: it is behind an interactive bot
wall that cannot be solved from CI.

Nothing here fails the build. An archive being slow, rate-limited or down is not
a reason to fail a release; the next run will try again.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/Alice-Sabrina-Ivy/asi-letter"
BASE_URL = "https://alice-sabrina-ivy.github.io/asi-letter/"
SWH_SAVE = "https://archive.softwareheritage.org/api/1/origin/save/git/url/"
WAYBACK_HOST = "web.archive.org"

# Save Page Now runs about three captures at once per account and answers HTTP 429
# beyond that (seen 2026-11-23 and 2026-12-14, with pages 8 s apart).
WAYBACK_DELAY_SECONDS = 30.0
# web.archive.org also throttles by address: it refuses or stalls new connections,
# and GitHub's runners share addresses with other users. A short block clears in a
# minute or two, so wait once. A long one outlasts any sensible wait (over 17
# minutes on 2026-12-16), so then leave the pages to a new machine.
WAYBACK_COOLDOWN = 120.0
# How often, and how many times, to ask whether the accepted captures finished.
WAYBACK_POLL_SECONDS = 30.0
WAYBACK_POLLS = 5
# A copy counts as saved only if this run made it (give or take a minute between
# clocks). A retry counts any copy under an hour old, even an earlier run's: Save Page
# Now hands that back instead of making a new one.
WAYBACK_MAX_AGE = 60.0
WAYBACK_MAX_AGE_RETRY = 3600.0


def warn(message: str) -> None:
    """Report a non-fatal failure. Under GitHub Actions it also becomes a
    ::warning:: annotation, so a failed archive shows on the run page instead of
    hiding in stderr under a green check."""

    print(f"  {message}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::archive: {message}")


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs-dir", type=Path, default=Path("docs"))
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--wayback-delay",
        type=float,
        default=WAYBACK_DELAY_SECONDS,
        help="Seconds between Save Page Now submissions (avoids HTTP 429).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be submitted without contacting any archive.",
    )
    parser.add_argument(
        "--wayback-only",
        action="store_true",
        help="Skip Software Heritage (for a retry after the Wayback Machine blocked a run).",
    )
    return parser.parse_args(list(argv))


def sitemap_urls(docs_dir: Path) -> List[str]:
    """Archive exactly what the sitemap publishes, so the two cannot disagree."""

    sitemap = docs_dir / "sitemap.xml"
    if not sitemap.exists():
        return [BASE_URL]
    urls = []
    for chunk in sitemap.read_text(encoding="utf-8").split("<loc>")[1:]:
        url = chunk.split("</loc>")[0].strip()
        if url.startswith(BASE_URL):
            urls.append(url)
    return urls or [BASE_URL]


def archive_software_heritage(timeout: float, dry_run: bool) -> None:
    print("Software Heritage (full git history)")
    target = f"{SWH_SAVE}{REPO_URL}/"
    if dry_run:
        print(f"  would POST {target}")
        return

    request = urllib.request.Request(
        target, data=b"", headers={"Accept": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        print(
            f"  accepted: request {payload.get('id')} "
            f"({payload.get('save_request_status')}/{payload.get('save_task_status')})"
        )
        remaining = response.headers.get("X-Ratelimit-Remaining")
        if remaining is not None:
            print(f"  rate limit remaining this hour: {remaining}")
    except urllib.error.HTTPError as exc:
        warn(f"Software Heritage not archived: HTTP {exc.code} {exc.reason}")
    except Exception as exc:  # network, timeout, malformed JSON
        warn(f"Software Heritage not archived: {exc}")


def report_blocked() -> None:
    """Tell archive-release.yml to try again on a new machine."""

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("blocked=true\n")


def wayback_call(connection: http.client.HTTPSConnection, path: str, keys: str = "", **fields: str) -> Tuple[int, Any]:
    """POST the fields to Save Page Now, or GET if there are none; return the HTTP
    status and the decoded JSON ({} if none).

    The connection stays open between calls: only new connections count towards the
    address throttle. After close(), http.client reopens it on the next request.
    """

    headers = {"Accept": "application/json", "User-Agent": "archive-release/1.0"}
    if fields:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["Authorization"] = f"LOW {keys}"
    try:
        connection.request("POST" if fields else "GET", path, urllib.parse.urlencode(fields) or None, headers)
        response = connection.getresponse()
        body = response.read()
        if response.status == 429:
            raise ConnectionError("HTTP 429")
    except (OSError, http.client.HTTPException) as exc:
        connection.close()
        raise ConnectionError(str(exc) or type(exc).__name__) from exc
    try:
        return response.status, json.loads(body)
    except ValueError:
        return response.status, {}


def indexed_copy(connection: http.client.HTTPSConnection, url: str, since: str) -> str:
    """Timestamp of the newest copy of url made since then, or "" if none is listed."""

    query = urllib.parse.urlencode({"url": url, "from": since, "fl": "timestamp", "output": "json"})
    _, rows = wayback_call(connection, f"/cdx/search/cdx?{query}")
    return rows[-1][0] if isinstance(rows, list) and len(rows) > 1 else ""  # rows[0] is the header


def archive_wayback(
    urls: List[str],
    timeout: float,
    dry_run: bool,
    delay: float = WAYBACK_DELAY_SECONDS,
    max_age: float = WAYBACK_MAX_AGE,
) -> None:
    print("\nWayback Machine (rendered pages)")
    access = os.environ.get("IA_ACCESS_KEY", "").strip()
    secret = os.environ.get("IA_SECRET_KEY", "").strip()

    if not (access and secret):
        print("  skipped: IA_ACCESS_KEY / IA_SECRET_KEY not set.")
        print("  Save Page Now refuses anonymous requests; generate keys at")
        print("  https://archive.org/account/s3.php and add them as repository secrets.")
        return
    if dry_run:
        for url in urls:
            print(f"  would submit {url}")
        return

    keys = f"{access}:{secret}"
    since = time.strftime("%Y%m%d%H%M%S", time.gmtime(time.time() - max_age))
    connection = http.client.HTTPSConnection(WAYBACK_HOST, timeout=timeout)
    waited = False
    pending = list(urls)
    retried = set()
    jobs = {}  # job id -> page
    while pending:
        url = pending[0]
        try:
            status, reply = wayback_call(connection, "/save", keys, url=url, skip_first_archive="1")
        except ConnectionError as exc:
            if waited:
                # A retry submits every page again; one saved within the hour is reused.
                warn(f"Wayback Machine blocked this machine ({exc}); not submitted: {' '.join(pending)}")
                report_blocked()
                return
            print(f"  blocked at {url} ({exc}); waiting {WAYBACK_COOLDOWN:.0f}s")
            time.sleep(WAYBACK_COOLDOWN)
            waited = True
            continue
        if status in (401, 403):
            # Wrong or revoked keys: worth saying plainly rather than
            # burying it among transient failures.
            warn(f"rejected {url}: HTTP {status} -- check IA_ACCESS_KEY / IA_SECRET_KEY")
            return
        pending.pop(0)
        if reply.get("job_id"):
            jobs[reply["job_id"]] = url
            print(f"  accepted {url}")
        elif status >= 500 and url not in retried:
            # Usually momentary (3 of 21 submissions on 2026-12-21): try once more, last.
            retried.add(url)
            pending.append(url)
            print(f"  HTTP {status} for {url}; trying again after the others")
        else:
            warn(f"not accepted {url}: {reply.get('message') or f'HTTP {status}'}")
        time.sleep(delay)

    # An accepted page is only queued, so ask until each one is saved.
    saved = 0
    reasons = {}  # job id -> why it isn't confirmed
    for _ in range(WAYBACK_POLLS):
        if not jobs:
            break
        time.sleep(WAYBACK_POLL_SECONDS)
        try:
            _, reply = wayback_call(connection, "/save/status", keys, job_ids=",".join(jobs))
            for item in reply if isinstance(reply, list) else [reply]:
                job = item.get("job_id")
                if job not in jobs or item.get("status") not in ("success", "error"):
                    continue
                stamp = item.get("timestamp") or ""
                if item["status"] == "error":
                    reasons[job] = item.get("message") or item.get("status_ext")
                elif stamp < since:
                    reasons[job] = f"the status still shows the copy from {stamp}"
                else:
                    saved += 1
                    print(f"  saved {jobs.pop(job)} ({stamp})")
            # For a page submitted twice in a day, the status keeps repeating the first
            # result (seen 2026-12-16 and 2026-12-21), so look in the index. It lists a
            # changed page within minutes, an unchanged one often much later or never.
            for job in [job for job in jobs if job in reasons]:
                stamp = indexed_copy(connection, jobs[job], since)
                if stamp:
                    saved += 1
                    print(f"  saved {jobs.pop(job)} ({stamp})")
        except ConnectionError:
            continue
    for job, url in jobs.items():
        warn(f"not confirmed {url}: {reasons.get(job, 'no result yet')}")
    connection.close()
    print(f"  confirmed: {saved} of {len(urls)} pages saved")


def main(argv: Optional[Iterable[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)

    docs_dir = args.docs_dir
    if not docs_dir.is_absolute():
        docs_dir = REPO_ROOT / docs_dir

    if not args.wayback_only:
        archive_software_heritage(args.timeout, args.dry_run)
    try:
        max_age = WAYBACK_MAX_AGE_RETRY if args.wayback_only else WAYBACK_MAX_AGE
        archive_wayback(sitemap_urls(docs_dir), args.timeout, args.dry_run, args.wayback_delay, max_age)
    except Exception as exc:  # type only: the message can quote the Authorization header
        warn(f"Wayback Machine not archived: {type(exc).__name__}")

    # Always succeed: an archive being unavailable is not a release failure.
    print("\nDone (archive failures never fail the build).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
