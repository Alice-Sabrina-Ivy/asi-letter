#!/usr/bin/env python3
"""List the letter proofs that still need OpenTimestamps work.

    missing   letter/ASI-Letter-v*.md.asc with no .asc.ots beside it
              (release.yml stamps it)
    pending   letter/ASI-Letter-v*.md.asc.ots with no Bitcoin attestation yet
              (release.yml runs `ots upgrade` on it)

Every pending proof is listed, not only the newest release's. release.yml used to
upgrade only the newest proof, so a release published before the previous one's
proof confirmed would have left that older proof pending for good, and the
hourly check would have reported nothing to do.

"Pending" means what the timestamp footer means by it: no Bitcoin attestation
(gen_timestamp_footer.block_heights() is empty). That is also what `ots upgrade`
treats as incomplete. Do not look for pending attestations instead: a complete
proof keeps its calendars' pending attestations beside the Bitcoin one.

Read-only and offline. Prints one path per line, relative to the repository
root, oldest release first; prints nothing when there is no work. Exit 0 either
way.

PYTHON 3.12
release.yml's "Anything to do?" step runs this before actions/setup-python, on
the runner's own python3 (3.12 on ubuntu-24.04), not on the pinned 3.14 the
pipeline uses. Keep this file and everything it imports (gen_timestamp_footer,
which imports sync_docs_with_latest) runnable on Python 3.12, or every run,
hourly ones included, fails at that step. tests/test_proof_status.py checks
their syntax against 3.12, and verify-releases.yml runs the tests on that same
system python3.

Usage:
    python3 scripts/proof_status.py [--missing] [--pending] [--letter-dir PATH]
With neither flag, lists both.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_timestamp_footer import block_heights  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]


def _ascs(letter_dir: Path) -> List[Path]:
    # Zero-padded dates in the names, so name order is release order.
    return sorted(letter_dir.glob("ASI-Letter-v*.md.asc"))


def missing_proofs(letter_dir: Path) -> List[Path]:
    """Each signature that has no proof file yet."""
    return [asc for asc in _ascs(letter_dir) if not asc.with_name(asc.name + ".ots").exists()]


def pending_proofs(letter_dir: Path) -> List[Path]:
    """Each proof that carries no Bitcoin attestation yet, whatever its release's age."""
    pending = []
    for asc in _ascs(letter_dir):
        ots = asc.with_name(asc.name + ".ots")
        if ots.exists() and not block_heights(ots):
            pending.append(ots)
    return pending


def _show(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--letter-dir", type=Path, default=Path("letter"))
    parser.add_argument("--missing", action="store_true", help="list signatures with no proof")
    parser.add_argument("--pending", action="store_true", help="list proofs with no Bitcoin attestation")
    args = parser.parse_args(None if argv is None else list(argv))

    letter_dir = args.letter_dir if args.letter_dir.is_absolute() else REPO_ROOT / args.letter_dir
    if not letter_dir.is_dir():
        raise SystemExit(f"Letter directory not found: {letter_dir}")
    both = not (args.missing or args.pending)
    found: List[Path] = []
    if args.missing or both:
        found += missing_proofs(letter_dir)
    if args.pending or both:
        found += pending_proofs(letter_dir)
    for path in found:
        print(_show(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
