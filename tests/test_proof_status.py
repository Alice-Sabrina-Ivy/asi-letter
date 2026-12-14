"""Regression tests for scripts/proof_status.py: which proofs release.yml stamps
or upgrades. Standard library only.

    python -m unittest discover -s tests -v

Every fixture lives in a temporary directory. letter/ is only ever read (one
test copies the first release's proof, which is final); nothing under letter/
or docs/ is written.

Fixtures are built byte for byte in the OpenTimestamps serialization
(python-opentimestamps, core/timestamp.py and core/notary.py): header magic,
version 1, OpSHA256, the .asc's digest, then one or more attestations. They are
structurally valid proofs (check_ots_digest accepts them, and so does the
opentimestamps library where installed), but their attestations are not real:
the Bitcoin one names a block that does not commit to them. That is all the
decision needs. It asks only whether a Bitcoin attestation is present; whether
the attestation verifies is `ots verify`'s job.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_ots_digest  # noqa: E402
import proof_status  # noqa: E402

MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
TAG_BITCOIN = bytes.fromhex("0588960d73d71901")
TAG_PENDING = bytes.fromhex("83dfe30d2ef90c8e")

# release.yml runs proof_status.py before actions/setup-python, on the runner's
# system python3: 3.12 on ubuntu-24.04.
RUNNER_SYSTEM_PYTHON = (3, 12)


def _varuint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _varbytes(data: bytes) -> bytes:
    return _varuint(len(data)) + data


def _pending(uri: str = "https://calendar.invalid") -> bytes:
    return TAG_PENDING + _varbytes(_varbytes(uri.encode()))


def _bitcoin(height: int) -> bytes:
    return TAG_BITCOIN + _varbytes(_varuint(height))


def proof(asc_bytes: bytes, *attestations: bytes) -> bytes:
    """A detached proof for asc_bytes. Attestations go in serialized (tag) order:
    every one but the last is prefixed 0xff 0x00, the last 0x00."""
    body = b"".join(b"\xff\x00" + a for a in attestations[:-1]) + b"\x00" + attestations[-1]
    return MAGIC + b"\x01\x08" + hashlib.sha256(asc_bytes).digest() + body


class ProofStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.letter = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def release(self, date: str, *attestations: bytes) -> Path:
        """Write a signed-release stand-in and, if attestations are given, its proof."""
        asc = self.letter / f"ASI-Letter-v{date}.md.asc"
        asc.write_bytes(f"-----BEGIN PGP SIGNED MESSAGE-----\nrelease {date}\n".encode())
        if attestations:
            asc.with_name(asc.name + ".ots").write_bytes(proof(asc.read_bytes(), *attestations))
        return asc

    def names(self, paths) -> list:
        return [p.name for p in paths]

    # --- the finding: an older pending proof behind a newer confirmed one ---

    def test_older_pending_proof_is_listed_behind_newer_confirmed_one(self) -> None:
        self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233), _pending())
        self.assertEqual(
            self.names(proof_status.pending_proofs(self.letter)),
            ["ASI-Letter-v2026.09.28.md.asc.ots"],
        )
        self.assertEqual(proof_status.missing_proofs(self.letter), [])

    def test_every_pending_proof_is_listed_oldest_first(self) -> None:
        self.release("2026.09.25", _pending())
        self.release("2026.09.28", _bitcoin(969046))
        self.release("2026.09.29", _pending())
        self.assertEqual(
            self.names(proof_status.pending_proofs(self.letter)),
            ["ASI-Letter-v2026.09.25.md.asc.ots", "ASI-Letter-v2026.09.29.md.asc.ots"],
        )

    def test_no_work_once_the_older_proof_confirms(self) -> None:
        older = self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233))
        self.assertTrue(proof_status.pending_proofs(self.letter))
        # What a successful `ots upgrade` does: the proof gains a Bitcoin attestation.
        older.with_name(older.name + ".ots").write_bytes(
            proof(older.read_bytes(), _bitcoin(969046), _pending())
        )
        self.assertEqual(proof_status.pending_proofs(self.letter), [])
        self.assertEqual(proof_status.missing_proofs(self.letter), [])

    # --- what counts as confirmed ---

    def test_leftover_pending_attestations_do_not_make_a_proof_pending(self) -> None:
        # Every committed proof still lists its calendars' pending attestations
        # beside the Bitcoin one. Only a missing Bitcoin attestation counts.
        self.release("2026.09.29", _bitcoin(969233), _pending("https://a.invalid"), _pending("https://b.invalid"))
        self.assertEqual(proof_status.pending_proofs(self.letter), [])

    def test_first_release_proof_counts_as_confirmed(self) -> None:
        real = REPO_ROOT / "letter" / "ASI-Letter-v2025.09.14.md.asc.ots"
        if not real.exists():
            self.skipTest("first release proof not in this checkout")
        asc = self.release("2025.09.14")
        shutil.copyfile(real, asc.with_name(asc.name + ".ots"))
        self.assertEqual(proof_status.pending_proofs(self.letter), [])

    def test_agrees_with_the_footer_definition(self) -> None:
        from gen_timestamp_footer import block_heights

        self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233))
        for ots in sorted(self.letter.glob("*.ots")):
            self.assertEqual(ots in proof_status.pending_proofs(self.letter), not block_heights(ots), ots.name)

    # --- missing proofs stay separate ---

    def test_missing_proof_is_listed_as_missing_not_pending(self) -> None:
        self.release("2026.09.28", _bitcoin(969046))
        self.release("2026.09.29")
        self.assertEqual(self.names(proof_status.missing_proofs(self.letter)), ["ASI-Letter-v2026.09.29.md.asc"])
        self.assertEqual(proof_status.pending_proofs(self.letter), [])

    # --- safety ---

    def test_reads_only(self) -> None:
        self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233))
        before = {p.name: p.read_bytes() for p in self.letter.iterdir()}
        with contextlib.redirect_stdout(io.StringIO()):
            proof_status.main(["--letter-dir", str(self.letter)])
        self.assertEqual({p.name: p.read_bytes() for p in self.letter.iterdir()}, before)

    def test_fixtures_are_proofs_of_their_signatures(self) -> None:
        # The repository's own proof reader accepts them (with the opentimestamps
        # library installed it deserializes them completely).
        self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233), _pending())
        for asc in sorted(self.letter.glob("*.asc")):
            ots = asc.with_name(asc.name + ".ots")
            self.assertEqual(
                check_ots_digest.proof_digest(ots.read_bytes()),
                hashlib.sha256(asc.read_bytes()).hexdigest(),
                ots.name,
            )

    # --- the command line release.yml calls ---

    def run_cli(self, *args: str) -> list:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(proof_status.main([*args, "--letter-dir", str(self.letter)]), 0)
        return [Path(line).name for line in out.getvalue().splitlines()]

    def test_cli_lists_work_and_prints_nothing_without_it(self) -> None:
        self.release("2026.09.25", _pending())
        self.release("2026.09.28", _bitcoin(969046))
        self.release("2026.09.29")
        self.assertEqual(self.run_cli("--pending"), ["ASI-Letter-v2026.09.25.md.asc.ots"])
        self.assertEqual(self.run_cli("--missing"), ["ASI-Letter-v2026.09.29.md.asc"])
        self.assertEqual(
            self.run_cli(), ["ASI-Letter-v2026.09.29.md.asc", "ASI-Letter-v2026.09.25.md.asc.ots"]
        )
        (self.letter / "ASI-Letter-v2026.09.25.md.asc.ots").write_bytes(
            proof((self.letter / "ASI-Letter-v2026.09.25.md.asc").read_bytes(), _bitcoin(968549))
        )
        (self.letter / "ASI-Letter-v2026.09.29.md.asc.ots").write_bytes(
            proof((self.letter / "ASI-Letter-v2026.09.29.md.asc").read_bytes(), _bitcoin(969233))
        )
        self.assertEqual(self.run_cli(), [])

    def test_paths_are_relative_to_the_repository_root(self) -> None:
        # release.yml passes each line to `ots upgrade` from the repository root.
        proof_file = REPO_ROOT / "letter" / "ASI-Letter-v2026.09.29.md.asc.ots"
        self.assertEqual(proof_status._show(proof_file), "letter/ASI-Letter-v2026.09.29.md.asc.ots")

    def test_runs_as_a_script_from_the_repository_root(self) -> None:
        # Exactly how release.yml calls it: `python3 scripts/proof_status.py` with
        # the repository root as the working directory. In verify-releases.yml
        # sys.executable is the runner's system python3, the same interpreter the
        # "Anything to do?" step uses.
        self.release("2026.09.28", _pending())
        self.release("2026.09.29", _bitcoin(969233))
        result = subprocess.run(
            [sys.executable, "-B", "scripts/proof_status.py", "--pending", "--letter-dir", str(self.letter)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            [Path(line).name for line in result.stdout.splitlines()],
            ["ASI-Letter-v2026.09.28.md.asc.ots"],
        )


class RunsOnTheRunnersSystemPython(unittest.TestCase):
    def test_helper_and_its_imports_are_python_3_12_syntax(self) -> None:
        """release.yml runs proof_status.py before setup-python, on python3 3.12.

        Newer syntax in it or in anything it imports would fail every release.yml
        run at its first step while release.py, on 3.14, still worked. Parsing as
        3.12 catches that on any newer Python, before a push; verify-releases.yml
        also runs these tests on that system python3, which catches the rest.
        (feature_version catches new syntax, not new library calls.)
        """
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys; from pathlib import Path; d = Path(sys.argv[1]).resolve(); "
                "sys.path.insert(0, str(d)); import proof_status; "
                "print('\\n'.join(sorted({m.__file__ for m in list(sys.modules.values()) "
                "if getattr(m, '__file__', None) and Path(m.__file__).resolve().parent == d})))",
                str(SCRIPTS),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        found = result.stdout.splitlines()
        modules = sorted(Path(line).name for line in found)
        self.assertIn("proof_status.py", modules)
        self.assertIn("gen_timestamp_footer.py", modules)
        for line in found:
            path = Path(line)
            with self.subTest(module=path.name):
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=RUNNER_SYSTEM_PYTHON)


if __name__ == "__main__":
    unittest.main()
