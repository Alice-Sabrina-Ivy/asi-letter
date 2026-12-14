#!/usr/bin/env python3
"""Check the finished site: the page must show exactly the signed words.

`release.py --check` proves only that each stage would regenerate its output
identically, which passes by construction in the job that just regenerated
everything. Nothing looked at the finished page. This does, read-only:

1. The letter on docs/index.html has exactly the words of docs/letter.md (the
   signed text), in order. The comparison strips Markdown syntax from the source
   and tags from the page and compares words. It deliberately does NOT use the
   Markdown library the renderer uses: a library change would alter both sides
   the same way and pass unnoticed.
2. Only one piece of site chrome lives inside the letter: the button bar after
   the sign-off. The sign-off itself is present.
3. The generated markers each appear exactly once and name the newest release.
4. Every in-page link (#...) points at an id that exists, and no id repeats.
5. Every Table of Contents entry is a link.
6. docs/overview.html still says what docs/overview.md says (it is maintained by
   hand and once drifted for weeks), and its JSON-LD fingerprint matches
   keys/FINGERPRINT.
7. Neither page writes a non-void HTML element as "<a ... />". A browser reads
   that as a tag that never closes, and it swallows the text after it. The words
   are all still in the file, so check 1 can't see it. This happened on
   2026-09-28: the heading "#" links hid every paragraph that followed a heading.
8. The newest release by date is the letter's "Most recent", which the letter
   defines as the release whose newest patch-notes entry carries the highest
   version. Every script picks the newest file by the date in its name, so:
   every release is named ASI-Letter-vYYYY.MM.DD.md (zero-padded); the newest
   one's first patch-notes entry is "### vX.Y.Z (YYYY-MM-DD)" with the file's
   date; its "**Version:**" line says the same version; no other entry in its
   notes uses that version; and the version is higher, compared as numbers, than
   every earlier release's (its own newest entry, or its RELEASES.json label).
9. docs/letter.md and docs/letter.md.asc have the SHA-512 that RELEASES.json
   records for its newest release. Stages 1, 2 and 5 each pick "newest" on their
   own; this binds them.

Usage:
    python3 scripts/check_site.py [--check]
    python3 scripts/check_site.py --draft drafts/<draft>.md
(--check is accepted so release.py can run every stage the same way; this
script never writes anything.) --draft runs only check 8, on an unsigned draft
taken as the next release and dated by its first patch-notes entry, so a label
mistake is caught before signing. It is for local use; CI never passes it.
Exit status 0 when every check passes.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS = REPO_ROOT / "docs"

RENDER_START = "<!-- render-letter:start -->"
RENDER_END = "<!-- render-letter:end -->"
SINGLE_MARKERS = (
    RENDER_START,
    RENDER_END,
    "<!-- structured-data:start -->",
    "<!-- structured-data:end -->",
    "<!-- OTS-START -->",
    "<!-- OTS-END -->",
)


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Accepted for release.py; no effect.")
    parser.add_argument("--draft", type=Path, metavar="PATH",
                        help="Check only the version label of an unsigned draft, as the next release.")
    return parser.parse_args(list(argv))


# --- words ---------------------------------------------------------------------

def tokens(text: str) -> List[str]:
    return re.findall(r"\w+|[^\w\s]", text)


def markdown_words(markdown: str) -> List[str]:
    """The words a reader sees in rendered Markdown, without rendering it."""

    text = re.sub(r"(?m)^[\s|:-]*-{3,}[\s|:-]*$", " ", markdown)    # table rule rows and --- breaks
    text = re.sub(r"\]\([^)]*\)", "]", text)                     # link targets
    text = re.sub(r"<(https?://[^>\s]+)>", r"\1", text)          # autolinks
    text = re.sub(r"(?m)^\s*(?:[-*_]\s*){3,}$", " ", text)       # thematic breaks
    text = re.sub(r"(?m)^\s*(#{1,6}|[-*+]|\d+\.|>)\s", " ", text)  # headings, list and quote markers
    text = re.sub(r"\\(.)", r"\1", text)                         # backslash escapes
    text = re.sub(r"[*_`\[\]|]", " ", text)                      # emphasis, code, brackets, table pipes
    return tokens(text)


def html_words(fragment: str) -> List[str]:
    fragment = re.sub(r"(?s)<script\b.*?</script>", " ", fragment)
    fragment = re.sub(r"<wbr\s*/?>", "", fragment)  # a line-break hint, not a space
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    fragment = html.unescape(fragment)
    fragment = re.sub(r"[*_`\[\]|]", " ", fragment)
    return tokens(fragment)


def compare(name: str, page: List[str], source: List[str], errors: List[str]) -> None:
    if page == source:
        return
    shown = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, page, source, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        errors.append(
            f"{name}: page and signed source differ ({op}): "
            f"page {' '.join(page[i1:i2])[:100]!r} vs source {' '.join(source[j1:j2])[:100]!r}"
        )
        shown += 1
        if shown == 5:
            errors.append(f"{name}: (further differences not shown)")
            break


# --- checks --------------------------------------------------------------------

def manifest_releases() -> List[dict]:
    return json.loads((REPO_ROOT / "letter" / "RELEASES.json").read_text(encoding="utf-8"))["releases"]


def latest_release() -> dict:
    return max(manifest_releases(), key=lambda r: r["version"])


def check_index(errors: List[str]) -> None:
    page = (DOCS / "index.html").read_text(encoding="utf-8")

    check_self_closing("index.html", page, errors)
    for marker in SINGLE_MARKERS:
        count = page.count(marker)
        if count != 1:
            errors.append(f"index.html: marker {marker} appears {count} times (expected 1)")
    if page.count(RENDER_START) != 1 or page.count(RENDER_END) != 1:
        return  # nothing below is meaningful without the letter block

    latest = latest_release()
    tag = "v" + latest["version"]
    if f'data-release-version="{tag}"' not in page:
        errors.append(f"index.html: data-release-version does not name the newest release {tag}")
    if not re.search(r"<!--\s*release-version:\s*" + re.escape(tag) + r"\s*-->", page):
        errors.append(f"index.html: release-version comment does not name {tag}")
    title = re.search(r"<title>([^<]*)</title>", page)
    expected = latest.get("label") or tag
    if not title or expected not in title.group(1):
        errors.append(f"index.html: <title> does not name {expected}")

    letter = page.split(RENDER_START, 1)[1].split(RENDER_END, 1)[0]

    navs = re.findall(r"<nav\b[^>]*>", letter)
    if len(navs) != 1 or 'id="cta-bar"' not in navs[0]:
        errors.append(f"index.html: expected exactly one <nav> (the button bar) inside the letter, found {len(navs)}")
    if letter.count('<footer class="signature">') != 1:
        errors.append("index.html: the sign-off footer is missing or repeated")

    # The button bar is site chrome; everything else inside the markers is the letter.
    words_only = re.sub(r'(?s)<nav class="cta-bar".*?</nav>', " ", letter)
    source = (DOCS / "letter.md").read_text(encoding="utf-8")
    compare("index.html", html_words(words_only), markdown_words(source), errors)

    ids = re.findall(r'\bid="([^"]+)"', page)
    seen, repeated = set(), set()
    for element_id in ids:
        (repeated if element_id in seen else seen).add(element_id)
    for element_id in sorted(repeated):
        errors.append(f"index.html: id {element_id!r} is used more than once")
    for target in sorted(set(re.findall(r'href="#([^"]*)"', page))):
        if target and html.unescape(target) not in seen:
            errors.append(f"index.html: link to #{target} has no target")

    toc = re.search(r'(?s)<h2 id="table-of-contents">.*?(?=<h2 )', letter)
    if not toc:
        errors.append("index.html: Table of Contents not found")
    else:
        for item in re.findall(r"(?s)<li>(.*?)</li>", toc.group(0)):
            if '<a href="#' not in item:
                errors.append(f"index.html: Table of Contents entry is not a link: {html_words(item)[:8]}")


# Elements HTML allows to end in "/>". Any other "<tag ... />" is read by a
# browser as an opening tag that never closes, which silently swallows what
# follows (every word is still in the file, so the word check can't see it).
VOID_ELEMENTS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
                 "meta", "source", "track", "wbr"}


def check_self_closing(name: str, page: str, errors: List[str]) -> None:
    html_only = re.sub(r"(?s)<svg\b.*?</svg>", " ", page)  # SVG may self-close anything
    html_only = re.sub(r"(?s)<script\b.*?</script>", " ", html_only)
    bad = sorted({tag.lower() for tag in re.findall(r"<([A-Za-z][\w-]*)\b[^<>]*/>", html_only)} - VOID_ELEMENTS)
    for tag in bad:
        errors.append(f"{name}: <{tag} ... /> is not self-closing in HTML; it swallows the content after it")


def check_overview(errors: List[str]) -> None:
    page = (DOCS / "overview.html").read_text(encoding="utf-8")
    source = (DOCS / "overview.md").read_text(encoding="utf-8")
    check_self_closing("overview.html", page, errors)

    heading = re.search(r"(?s)<h1>(.*?)</h1>", page)
    content = re.search(r'(?s)<div class="content">(.*?)</div>\s*<nav class="footer-nav">', page)
    if not heading or not content:
        errors.append("overview.html: expected an <h1> and <div class=\"content\"> followed by the footer nav")
        return
    compare("overview.html", html_words(heading.group(1) + " " + content.group(1)), markdown_words(source), errors)

    fingerprint = "".join(
        ch for ch in (REPO_ROOT / "keys" / "FINGERPRINT").read_text(encoding="utf-8-sig") if ch in "0123456789abcdefABCDEF"
    ).upper()
    declared = re.findall(r"openpgp4fpr:([0-9A-Fa-f]{40})", page)
    if not declared or any(value.upper() != fingerprint for value in declared):
        errors.append(f"overview.html: JSON-LD fingerprint {declared} does not match keys/FINGERPRINT {fingerprint}")


# --- release order (check 8) and published copies (check 9) ---------------------

RE_RELEASE_NAME = re.compile(r"ASI-Letter-v(\d{4})\.(\d{2})\.(\d{2})\.md")
# How patch notes name a release: "### v1.4.2 (2026-09-29)", "* **v1.4.0 (2026-09-25):**".
RE_LABEL = re.compile(r"\bv(\d+\.\d+\.\d+) \((\d{4})-(\d{2})-(\d{2})\)")
RE_FIRST_ENTRY = re.compile(r"### (v\d+\.\d+\.\d+) \((\d{4})-(\d{2})-(\d{2})\)[ \t]*")
RE_HEADING = re.compile(r"(?m)^#{1,6}[ \t].*$")
SIGNED_FIX = "Fix the draft and sign a corrected release to replace this one; never edit a signed file."
DRAFT_FIX = "Fix the draft before signing it."


def version_key(label: str) -> Tuple[int, ...]:
    """Compare versions as numbers, so v1.10.0 comes after v1.9.0."""

    return tuple(int(part) for part in label.lstrip("v").split("."))


def own_label(text: str) -> Optional[str]:
    """A release's own newest patch-notes version. Releases up to v1.2.5 put it in
    the heading ("## Patch notes — v1.2.5 (2026-03-11)"), later ones in the first
    heading under it ("### v1.4.2 (2026-09-29)"). None when there is no vX.Y.Z
    entry: the first three releases have none of their own (signed as v1.0, v1.01
    and v1.02), so the newest release's record labels them."""

    heading = re.search(r"(?m)^## Patch notes\b.*$", text)
    if heading is None:
        return None
    line = heading.group(0)
    if line.rstrip() == "## Patch notes":
        entry = RE_HEADING.search(text, heading.end())
        line = entry.group(0) if entry else ""
    match = RE_LABEL.search(line)
    return f"v{match.group(1)}" if match else None


def label_problems(letter: Path, labels: Dict[str, Optional[str]], draft: Optional[Path] = None) -> List[str]:
    """Why the newest release by date might not be the letter's "Most recent" (check 8).

    ``labels`` maps release dates (YYYY.MM.DD) to their labels in RELEASES.json.
    With ``draft``, the draft is checked as the next release, dated by its first
    patch-notes entry, instead of the newest release in ``letter``.
    """

    problems: List[str] = []
    releases: List[Tuple[str, Path]] = []
    for path in letter.glob("ASI-Letter-v*.md"):
        match = RE_RELEASE_NAME.fullmatch(path.name)
        if match:
            releases.append((".".join(match.groups()), path))
        else:
            problems.append(
                f"letter/{path.name} is not named ASI-Letter-vYYYY.MM.DD.md, so the scripts disagree on "
                "whether it is the newest release. Upload it and its .asc again under a zero-padded name "
                "and delete this copy (the file name is not part of what was signed)."
            )
    releases.sort()
    if draft is not None:
        name, text, fix = str(draft), draft.read_text(encoding="utf-8"), DRAFT_FIX
        previous = releases[-1] if releases else None
    elif releases:
        (date, path), previous = releases[-1], (releases[-2] if len(releases) > 1 else None)
        name, text, fix = f"letter/{path.name}", path.read_text(encoding="utf-8"), SIGNED_FIX
    else:
        return problems

    heading = re.search(r"(?m)^## Patch notes[ \t]*$", text)
    entry = RE_HEADING.search(text, heading.end()) if heading else None
    first = RE_FIRST_ENTRY.fullmatch(entry.group(0)) if entry else None
    if first is None:
        found = repr(entry.group(0)) if entry else "no entry" if heading else "no line '## Patch notes'"
        problems.append(
            f"{name}: the first entry under '## Patch notes' must name this release as "
            f"'### vX.Y.Z (YYYY-MM-DD)'; found {found}. {fix}"
        )
        return problems
    label, entry_date = first.group(1), ".".join(first.group(2, 3, 4))
    shown_date = "-".join(first.group(2, 3, 4))

    if draft is not None:
        if previous and entry_date <= previous[0]:
            problems.append(
                f"{name}: its first patch-notes entry is dated {shown_date}, not after the newest release "
                f"({previous[0]}). A release is named, and picked as the newest, by that date. {fix}"
            )
    elif entry_date != date:
        problems.append(
            f"{name}: its first patch-notes entry, '{entry.group(0).strip()}', is dated {shown_date}, but the "
            f"file is dated {date}. A new release needs its own first entry, with its own date. {fix}"
        )
    elif labels.get(date) != label:
        given = f"the label {labels[date]}" if labels.get(date) else "no label"
        problems.append(
            f"letter/RELEASES.json gives the {date} release {given}, not {label}. Regenerate it with "
            f"scripts/release.py; if that does not help, another "
            f"'vX.Y.Z ({shown_date})' earlier in {name} names this release first."
        )

    versions = [found or "nothing" for found in re.findall(r"(?m)^\*\*Version:\*\*[ \t]*(\S*)", text)]
    if not versions or any(version != label for version in versions):
        said = f"says {', '.join(versions)}" if versions else "is missing"
        problems.append(
            f"{name}: its '**Version:**' line {said}, but its first patch-notes entry is {label}; "
            f"the two must match. {fix}"
        )

    notes = text[heading.end():]
    end = re.search(r"(?m)^## ", notes)
    named = RE_LABEL.findall(notes[:end.start()] if end else notes)
    dates = ["-".join(found[1:]) for found in named if f"v{found[0]}" == label]
    if len(dates) > 1:
        problems.append(
            f"{name}: {label} names {len(dates)} patch-notes entries ({', '.join(dates)}); "
            f"each version names one release. {fix}"
        )

    if previous:
        before, earlier = previous
        known, source = own_label(earlier.read_text(encoding="utf-8")), "its own newest patch-notes entry"
        if known is None:
            known = labels.get(before)
            source = "RELEASES.json, as that file has no 'vX.Y.Z (YYYY-MM-DD)' entry of its own"
        if known is None:
            problems.append(
                f"cannot tell which version the previous release letter/{earlier.name} is: it has no "
                f"'vX.Y.Z (YYYY-MM-DD)' patch-notes entry and RELEASES.json gives it no label. List it in "
                f"{name}'s patch notes as 'vX.Y.Z ({before.replace('.', '-')})'. {fix}"
            )
        elif version_key(label) <= version_key(known):
            problems.append(
                f"{name}: {label} is not higher than {known}, the version of the previous release "
                f"letter/{earlier.name} (from {source}). The letter counts the highest version as the most "
                f"recent release, while the site publishes the newest date. {fix}"
            )
        # "Most recent" is the highest version of all, not only the previous release's:
        # two low releases in a row must not pass because each beats the one before.
        highest = max(
            ((version_key(found), found, path.name) for day, path in (releases if draft is not None else releases[:-1])
             for found in [own_label(path.read_text(encoding="utf-8")) or labels.get(day)] if found),
            default=None,
        )
        if highest and (known is None or highest[0] > version_key(known)) and version_key(label) <= highest[0]:
            problems.append(
                f"{name}: {label} is not higher than {highest[1]}, the highest earlier version "
                f"(letter/{highest[2]}). The letter counts the highest version as the most recent release, "
                f"while the site publishes the newest date. {fix}"
            )
    return problems


def check_published_copies(errors: List[str], latest: dict, docs: Path = DOCS) -> None:
    """docs/letter.md and docs/letter.md.asc must be the manifest's newest release (check 9)."""

    for key, copy in (("md", "letter.md"), ("asc", "letter.md.asc")):
        recorded = (latest.get("files") or {}).get(key) or {}
        path = docs / copy
        actual = hashlib.sha512(path.read_bytes()).hexdigest() if path.is_file() else None
        if actual is None or actual != recorded.get("sha512"):
            errors.append(
                f"docs/{copy} is not {recorded.get('path', 'the ' + key + ' file')}, the newest release in "
                "letter/RELEASES.json (SHA-512 differs). Run scripts/release.py again; if this persists, "
                "the scripts disagree on which release is the newest."
            )


def main(argv: Iterable[str]) -> int:
    args = parse_args(argv)
    if args.draft is not None and not args.draft.is_file():
        print(f"FAIL {args.draft}: no such file")
        return 1
    labels = {release["version"]: release.get("label") for release in manifest_releases()}
    errors = label_problems(REPO_ROOT / "letter", labels, args.draft)
    if args.draft is None:
        check_published_copies(errors, latest_release())
        check_index(errors)
        check_overview(errors)
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    if args.draft is not None:
        text = args.draft.read_text(encoding="utf-8")
        notes = re.search(r"(?m)^## Patch notes[ \t]*$", text)
        first = RE_FIRST_ENTRY.search(text, notes.end())
        release = f"ASI-Letter-v{'.'.join(first.group(2, 3, 4))}.md"
        print(f"  {args.draft}: its version, date and **Version:** line follow the newest release. "
              f"Name it {release} before signing, and upload it with {release}.asc.")
        return 0
    print("  site shows exactly the signed text; markers, links and contents check out")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
