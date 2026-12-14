"""Regression tests for scripts/gen_timestamp_footer.py. Standard library only.

    python -m unittest discover -s tests -v

Fixtures are copied from letter/ into a temporary directory. Nothing under
letter/ or docs/ is written.
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LETTER = REPO / "letter"
sys.path.insert(0, str(REPO / "scripts"))

import gen_timestamp_footer as footer  # noqa: E402

# Real releases with complete proofs (Bitcoin attestations, earliest first).
FIRST = "2025.09.14"     # v1.0.0: 915041, 915042, 915046, 915128
PREVIOUS = "2026.09.28"  # v1.4.1: 969046
CURRENT = "2026.09.29"   # v1.4.2: 969233, 969240, 969244, 969251

PENDING = "Bitcoin anchoring pending. Proof will update automatically."
PENDING_TAG = bytes.fromhex("83dfe30d2ef90c8e")  # OpenTimestamps pending (calendar) attestation


def paragraph(html: str, element_id: str):
    match = re.search(rf'<p id="{element_id}"[^>]*>(.*?)</p>', html)
    return match.group(1) if match else None


class FooterNamesTheReleaseOnThePage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def add(self, date: str, proof: bool = True) -> Path:
        stem = f"ASI-Letter-v{date}.md"
        for suffix in ("", ".asc"):
            shutil.copyfile(LETTER / (stem + suffix), self.dir / (stem + suffix))
        ots = self.dir / (stem + ".asc.ots")
        if proof:
            shutil.copyfile(LETTER / (stem + ".asc.ots"), ots)
        return ots

    def test_current_release_without_proof_is_pending(self):
        # A failed `ots stamp` publishes the new release with no proof yet.
        self.add(FIRST)
        self.add(PREVIOUS)
        self.add(CURRENT, proof=False)
        html = footer.render_footer(self.dir)
        self.assertEqual(paragraph(html, "ots-line"), PENDING)
        self.assertNotIn("969046", html)  # the previous release's block
        self.assertIn("The first release (2025-09-14)", paragraph(html, "ots-first"))
        self.assertIn(">915041<", paragraph(html, "ots-first"))

    def test_current_proof_not_yet_in_bitcoin_is_pending(self):
        self.add(FIRST)
        self.add(PREVIOUS)
        ots = self.add(CURRENT)
        ots.write_bytes(ots.read_bytes().replace(footer.ATTESTATION_TAG, PENDING_TAG))
        html = footer.render_footer(self.dir)
        self.assertEqual(paragraph(html, "ots-line"), PENDING)
        self.assertNotIn("969046", html)

    def test_current_proof_names_its_earliest_block(self):
        self.add(FIRST)
        self.add(PREVIOUS)
        self.add(CURRENT)
        line = paragraph(footer.render_footer(self.dir), "ots-line")
        self.assertIn("block/969233", line)
        self.assertIn("<strong>969233</strong>", line)
        self.assertNotIn("969240", line)
        self.assertNotIn("969046", line)

    def test_first_release_is_the_oldest_release_not_the_oldest_proof(self):
        self.add(FIRST, proof=False)
        self.add(PREVIOUS)
        self.add(CURRENT)
        html = footer.render_footer(self.dir)
        self.assertIsNone(paragraph(html, "ots-first"))  # never "first release (2026-09-28)"
        self.assertIn("<strong>969233</strong>", paragraph(html, "ots-line"))

    def test_first_release_line_uses_earliest_of_several_attestations(self):
        self.add(FIRST)
        self.add(CURRENT)
        first = paragraph(footer.render_footer(self.dir), "ots-first")
        self.assertIn(">915041<", first)
        self.assertNotIn("915128", first)

    def test_proof_without_its_release_is_ignored(self):
        self.add(FIRST)
        self.add(PREVIOUS)
        shutil.copyfile(LETTER / f"ASI-Letter-v{CURRENT}.md.asc.ots", self.dir / f"ASI-Letter-v{CURRENT}.md.asc.ots")
        line = paragraph(footer.render_footer(self.dir), "ots-line")
        self.assertIn("<strong>969046</strong>", line)  # the page shows 2026.09.28


if __name__ == "__main__":
    unittest.main()
