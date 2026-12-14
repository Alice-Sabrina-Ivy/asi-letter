"""Regression tests for check_site.py's release checks (8 and 9). Standard library only.

    python -m unittest discover -s tests -v

The letter makes the most recent release the one whose newest patch-notes entry
carries the highest version; every script picks the newest file by date. These
tests run the checks on temporary copies of the real releases, changed the ways a
new release could plausibly go wrong. Nothing under letter/ or docs/ is written.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
LETTER = REPO / "letter"
sys.path.insert(0, str(REPO / "scripts"))

import check_site  # noqa: E402
from gen_releases_manifest import release_labels  # noqa: E402

NEWEST = "2026.09.29"  # v1.4.2; the fixtures stop here, so later real releases don't change them
NEW = "2026.12.20"     # a synthetic next release
ENTRY = "### v1.4.2 (2026-09-29)\n"
VERSION = "**Version:** v1.4.2\n"


def release_text(entry=None, version=None, source=NEWEST):
    """The text of a real release, with a new first patch-notes entry and Version line."""

    text = (LETTER / f"ASI-Letter-v{source}.md").read_text(encoding="utf-8")
    assert text.count(ENTRY) == 1 and text.count(VERSION) == 1
    if entry is not None:
        text = text.replace(ENTRY, f"{entry}\n\n* **Housekeeping:** A synthetic change.\n\n{ENTRY}")
    if version is not None:
        text = text.replace(VERSION, f"**Version:** {version}\n")
    return text


def write(path, text):
    path.write_bytes(text.encode("utf-8"))  # LF, as the repo stores releases


class Fixture(unittest.TestCase):
    """A temporary letter/ holding copies of the real releases up to NEWEST."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="asi-labels-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.letter = self.root / "letter"
        self.letter.mkdir()
        for path in LETTER.glob("ASI-Letter-v*.md"):
            match = check_site.RE_RELEASE_NAME.fullmatch(path.name)
            if match and ".".join(match.groups()) <= NEWEST:
                shutil.copyfile(path, self.letter / path.name)

    def add(self, entry=None, version=None, name=f"ASI-Letter-v{NEW}.md"):
        write(self.letter / name, release_text(entry, version))

    def problems(self, draft=None):
        # The labels RELEASES.json would get from gen_releases_manifest for this folder.
        return check_site.label_problems(self.letter, release_labels(self.letter), draft)

    def assertProblem(self, text, problems):
        self.assertTrue(any(text in problem for problem in problems), f"{text!r} not in {problems}")


class NewestRelease(Fixture):
    def test_current_releases_pass(self):
        self.assertEqual(self.problems(), [])

    def test_good_next_release_passes(self):
        self.add("### v1.4.3 (2026-12-20)", "v1.4.3")
        self.assertEqual(self.problems(), [])

    def test_forgotten_entry_fails(self):
        # A new file whose notes still start with the previous release's entry.
        self.add()
        problems = self.problems()
        self.assertProblem("'### v1.4.2 (2026-09-29)', is dated 2026-09-29, but the file is dated 2026.12.20", problems)
        self.assertProblem("v1.4.2 is not higher than v1.4.2", problems)

    def test_reused_label_fails(self):
        self.add("### v1.4.2 (2026-12-20)")
        problems = self.problems()
        self.assertProblem("v1.4.2 is not higher than v1.4.2, the version of the previous release "
                           "letter/ASI-Letter-v2026.09.29.md (from its own newest patch-notes entry)", problems)
        self.assertProblem("v1.4.2 names 2 patch-notes entries (2026-12-20, 2026-09-29)", problems)

    def test_lower_label_fails(self):
        self.add("### v1.3.9 (2026-12-20)", "v1.3.9")
        self.assertEqual(len(self.problems()), 1)
        self.assertProblem("v1.3.9 is not higher than v1.4.2", self.problems())

    def test_two_low_releases_in_a_row_fail(self):
        # Each beats the release before it, but neither is the highest version.
        self.add("### v1.3.5 (2026-12-20)", "v1.3.5")
        self.add("### v1.3.6 (2026-12-21)\n\n* **Housekeeping:** Another synthetic change.\n\n"
                 "### v1.3.5 (2026-12-20)", "v1.3.6", name="ASI-Letter-v2026.12.21.md")
        self.assertProblem("v1.3.6 is not higher than v1.4.2, the highest earlier version "
                           "(letter/ASI-Letter-v2026.09.29.md)", self.problems())

    def test_bumped_label_with_old_date_fails(self):
        self.add("### v1.4.3 (2026-09-29)", "v1.4.3")
        # Unchecked, the manifest would silently relabel the 2026-09-29 release v1.4.3.
        self.assertEqual(release_labels(self.letter)["2026.09.29"], "v1.4.3")
        self.assertEqual(self.problems(), [
            "letter/ASI-Letter-v2026.12.20.md: its first patch-notes entry, '### v1.4.3 (2026-09-29)', is dated "
            "2026-09-29, but the file is dated 2026.12.20. A new release needs its own first entry, with its own "
            "date. " + check_site.SIGNED_FIX
        ])

    def test_unpadded_file_name_fails(self):
        # sync_docs_with_latest would publish it as the newest; the manifest would skip it.
        self.add("### v1.4.3 (2026-10-01)", "v1.4.3", name="ASI-Letter-v2026.10.1.md")
        problems = self.problems()
        self.assertEqual(len(problems), 1, problems)
        self.assertProblem("letter/ASI-Letter-v2026.10.1.md is not named ASI-Letter-vYYYY.MM.DD.md", problems)

    def test_version_line_must_match(self):
        self.add("### v1.4.3 (2026-12-20)")  # Version line left at v1.4.2
        self.assertEqual(self.problems(), [
            "letter/ASI-Letter-v2026.12.20.md: its '**Version:**' line says v1.4.2, but its first patch-notes "
            "entry is v1.4.3; the two must match. " + check_site.SIGNED_FIX
        ])

    def test_version_line_must_exist(self):
        self.add("### v1.4.3 (2026-12-20)", "v1.4.3")
        path = self.letter / f"ASI-Letter-v{NEW}.md"
        write(path, path.read_text(encoding="utf-8").replace("**Version:** v1.4.3\n", ""))
        self.assertProblem("its '**Version:**' line is missing", self.problems())

    def test_first_entry_must_be_a_version_heading(self):
        for heading in ("### Version 1.4.3 (2026-12-20)", "#### v1.4.3 (2026-12-20)", "### v1.4.3 (2026-12-20) draft"):
            with self.subTest(heading=heading):
                self.add(heading, "v1.4.3")
                self.assertProblem(f"found {heading!r}", self.problems())

    def test_versions_compare_as_numbers_not_text(self):
        previous = self.letter / f"ASI-Letter-v{NEWEST}.md"
        write(previous, release_text(version="v1.9.0").replace(ENTRY, "### v1.9.0 (2026-09-29)\n"))
        self.add("### v1.10.0 (2026-12-20)", "v1.10.0")
        self.assertLess("v1.10.0", "v1.9.0")  # as text, v1.10.0 would come first
        self.assertEqual(self.problems(), [])

        write(previous, release_text(version="v1.10.0").replace(ENTRY, "### v1.10.0 (2026-09-29)\n"))
        self.add("### v1.9.1 (2026-12-20)", "v1.9.1")
        self.assertProblem("v1.9.1 is not higher than v1.10.0", self.problems())

    def test_previous_version_falls_back_to_the_manifest(self):
        # A previous release with no entry of its own is compared with its RELEASES.json label.
        previous = self.letter / f"ASI-Letter-v{NEWEST}.md"
        write(previous, release_text().replace(ENTRY, "### Changes\n"))
        self.add("### v1.4.2 (2026-12-20)")
        self.assertProblem("v1.4.2 is not higher than v1.4.2, the version of the previous release letter/"
                           "ASI-Letter-v2026.09.29.md (from RELEASES.json, as that file has no", self.problems())
        self.assertProblem("cannot tell which version the previous release letter/ASI-Letter-v2026.09.29.md is",
                           check_site.label_problems(self.letter, {}))

    def test_manifest_label_must_match(self):
        self.add("### v1.4.3 (2026-12-20)", "v1.4.3")
        labels = release_labels(self.letter)
        self.assertEqual(check_site.label_problems(self.letter, labels), [])
        labels[NEW] = "v1.4.2"
        self.assertProblem("RELEASES.json gives the 2026.12.20 release the label v1.4.2, not v1.4.3",
                           check_site.label_problems(self.letter, labels))

    def test_every_release_since_v1_3_0_passes_except_the_v1_3_2_slip(self):
        # From v1.3.0 the notes use '### vX.Y.Z (date)' headings and a Version line.
        # v1.3.2's Version line said v1.3.1; the check would have stopped it.
        for path in sorted(self.letter.glob("*.md"), reverse=True):
            if path.name < "ASI-Letter-v2026.03.14.md":
                break
            with self.subTest(newest=path.name):
                expected = [] if path.name != "ASI-Letter-v2026.06.10.md" else [
                    "letter/ASI-Letter-v2026.06.10.md: its '**Version:**' line says v1.3.1, but its first "
                    "patch-notes entry is v1.3.2; the two must match. " + check_site.SIGNED_FIX
                ]
                self.assertEqual(self.problems(), expected)
            path.unlink()


class AllRealReleases(unittest.TestCase):
    def test_every_real_release_passes(self):
        # Unlike the fixtures, this includes any release added after NEWEST.
        self.assertEqual(check_site.label_problems(LETTER, release_labels(LETTER)), [])


class Draft(Fixture):
    def draft(self, entry=None, version=None):
        path = self.root / "draft.md"
        write(path, release_text(entry, version))
        return self.problems(draft=path)

    def test_good_draft_passes(self):
        self.assertEqual(self.draft("### v1.4.3 (2026-12-20)", "v1.4.3"), [])

    def test_draft_mistakes_fail(self):
        self.assertProblem("is dated 2026-09-29, not after the newest release (2026.09.29)", self.draft())
        self.assertProblem("v1.3.9 is not higher than v1.4.2", self.draft("### v1.3.9 (2026-12-20)", "v1.3.9"))
        self.assertProblem("'**Version:**' line says v1.4.2", self.draft("### v1.4.3 (2026-12-20)"))
        self.assertTrue(all(p.endswith(check_site.DRAFT_FIX) for p in self.draft()))

    def test_draft_command_checks_only_the_label(self):
        manifest = {"releases": [{"version": d, "label": l} for d, l in release_labels(self.letter).items()]}
        write(self.letter / "RELEASES.json", json.dumps(manifest))
        good, bad = self.root / "good.md", self.root / "bad.md"
        write(good, release_text("### v1.4.3 (2026-12-20)", "v1.4.3"))
        write(bad, release_text("### v1.4.3 (2026-12-20)"))
        with mock.patch.object(check_site, "REPO_ROOT", self.root), \
             mock.patch.object(check_site, "check_index") as index, \
             mock.patch("builtins.print"):
            self.assertEqual(check_site.main(["--draft", str(good)]), 0)
            self.assertEqual(check_site.main(["--draft", str(bad)]), 1)
        index.assert_not_called()

    def test_draft_command_names_the_file_to_sign_and_fails_cleanly_on_a_missing_draft(self):
        manifest = {"releases": [{"version": d, "label": l} for d, l in release_labels(self.letter).items()]}
        write(self.letter / "RELEASES.json", json.dumps(manifest))
        good = self.root / "good.md"
        write(good, release_text("### v1.4.3 (2026-12-20)", "v1.4.3"))
        with mock.patch.object(check_site, "REPO_ROOT", self.root), mock.patch("builtins.print") as out:
            self.assertEqual(check_site.main(["--draft", str(good)]), 0)
            self.assertIn("Name it ASI-Letter-v2026.12.20.md before signing", out.call_args[0][0])
            self.assertEqual(check_site.main(["--draft", str(self.root / "missing.md")]), 1)
            self.assertTrue(out.call_args[0][0].startswith("FAIL "))


class PublishedCopies(unittest.TestCase):
    """docs/letter.md and docs/letter.md.asc must be RELEASES.json's newest release."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="asi-docs-")
        self.addCleanup(tmp.cleanup)
        self.docs = Path(tmp.name)
        self.latest = check_site.latest_release()
        shutil.copyfile(REPO / self.latest["files"]["md"]["path"], self.docs / "letter.md")
        shutil.copyfile(REPO / self.latest["files"]["asc"]["path"], self.docs / "letter.md.asc")

    def errors(self):
        errors = []
        check_site.check_published_copies(errors, self.latest, self.docs)
        return errors

    def test_newest_release_passes(self):
        self.assertEqual(self.errors(), [])

    def test_other_release_text_fails(self):
        older = max((r for r in check_site.manifest_releases() if r["version"] < self.latest["version"]),
                    key=lambda r: r["version"])
        shutil.copyfile(REPO / older["files"]["md"]["path"], self.docs / "letter.md")
        errors = self.errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith(f"docs/letter.md is not {self.latest['files']['md']['path']}"), errors)

    def test_other_release_signature_fails(self):
        (self.docs / "letter.md.asc").write_bytes((self.docs / "letter.md.asc").read_bytes() + b"\n")
        self.assertEqual(len(self.errors()), 1)
        self.assertIn("docs/letter.md.asc is not", self.errors()[0])


class SiteCheckRunsThem(unittest.TestCase):
    def test_main_fails_on_a_release_problem(self):
        with mock.patch.object(check_site, "label_problems", return_value=["x"]), \
             mock.patch.object(check_site, "check_published_copies"), \
             mock.patch.object(check_site, "check_index"), \
             mock.patch.object(check_site, "check_overview"), \
             mock.patch("builtins.print"):
            self.assertEqual(check_site.main([]), 1)

    def test_main_fails_on_a_published_copy_problem(self):
        with mock.patch.object(check_site, "label_problems", return_value=[]), \
             mock.patch.object(check_site, "check_published_copies", lambda errors, latest: errors.append("x")), \
             mock.patch.object(check_site, "check_index"), \
             mock.patch.object(check_site, "check_overview"), \
             mock.patch("builtins.print"):
            self.assertEqual(check_site.main([]), 1)


if __name__ == "__main__":
    unittest.main()
