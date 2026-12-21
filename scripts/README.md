# Scripts

This directory collects automation helpers that keep the published assets in
sync with the latest signed ASI Letter and provide tooling for
cryptographic/OTS maintenance. The most common workflow is driven by
`release.py`, which orchestrates the individual steps so contributors do not
need to remember the correct order. The sections below describe each script and
the related continuous validation jobs in more detail.

## Release orchestration

### `release.py`

```
python3 scripts/release.py [--check|--dry-run] [--skip-sync] [--skip-manifest] [--skip-metadata] [--skip-render] [--skip-artifacts] [--skip-discovery] [--skip-timestamp] [--skip-site-check]
```

* Runs the scripts in the following order, aborting on the first failure:
  1. `sync_docs_with_latest.py`
  2. `gen_releases_manifest.py`
  3. `update_version_metadata.py`
  4. `render_index_html.py`
  5. `publish_latest_artifacts.py`
  6. `gen_discovery.py`
  7. `gen_timestamp_footer.py`
  8. `check_site.py` (read-only)
* Pass `--check` or `--dry-run` to forward the read-only mode supported by the
  underlying tools. This is useful in CI or when verifying that the working tree
  is already up to date.
* Advanced users can re-run a specific stage by combining the `--skip-…`
  switches shown above.

When regenerating assets for a new release you can simply run:

```
python3 scripts/release.py
```

If you prefer `make`, use the `release` target described below.

### `sync_docs_with_latest.py`

Copies the newest signed Markdown file in `letter/` to `docs/letter.md`. The
script discovers the most recent `ASI-Letter-vYYYY.MM.DD.md`, ensures the
matching `.asc` signature exists, and writes the Markdown into the docs tree.

```
python3 scripts/sync_docs_with_latest.py [--letter-dir PATH] [--docs-dir PATH] [--check]
```

`--check` exits with status 1 when the docs need to be refreshed, which is how
CI detects out-of-sync content.

### `gen_releases_manifest.py`

Builds `letter/RELEASES.json` using standard Python tooling so the manifest can
be regenerated anywhere. It imports trusted keys from `keys/`, validates the
`keys/FINGERPRINT` file, collects metadata for every markdown/signature/proof
triple, and serializes the result in a stable order. The script keeps the
existing `updated` timestamp when only that field would change.

Each file entry records its `size`, `sha256` and `sha512`. SHA-512 is the
project's hash going forward: from v1.4.1 the letter names an accepted release by
the SHA-512 of its `.md.asc`. SHA-256 stays because it is what each `.asc.ots`
commits to (OpenTimestamps has no SHA-512), and older records may use it.

Each file entry also has a `url` that downloads it (`raw.githubusercontent.com`,
`main` branch). Each release has a `label`, its version number such as `v1.4.1`,
read from the newest release's patch notes, where every release is listed as
`vX.Y.Z (YYYY-MM-DD)`. A release that the patch notes do not list gets no
label, and nothing else changes. The newest release is the exception:
`check_site.py` fails the build unless its own first patch-notes entry labels
it, with its date and a version higher than the release before it (check 8
below).

```
python3 scripts/gen_releases_manifest.py [--output PATH] [--check]
```

### `update_version_metadata.py`

Reads `letter/RELEASES.json`, selects the newest release, and rewrites known
version placeholders (page title, data attributes, and HTML comments) in site
artifacts such as `docs/index.html`.

It also regenerates the schema.org JSON-LD block between the
`<!-- structured-data:start -->` / `<!-- structured-data:end -->` markers in
`docs/index.html`. That block carries `version` and `dateModified`, so it is
rebuilt wholesale on every run rather than hand-maintained. `datePublished` is
derived from the *oldest* manifest entry, `version`/`dateModified` from the
newest. The payload is serialized with `json.dumps` (not string-built) so values
are escaped correctly inside the `<script>` element.

The page title (`ASI Letter: to a future artificial superintelligence — v1.4.1`)
and the JSON-LD `version` (`v1.4.1`) use the release's `label` from the manifest,
and fall back to the date version (`v2026.09.28`) when there is none. The title
spells out "artificial superintelligence", since "ASI" alone is ambiguous in
search, and leaves out the date to stay near the ~60 characters search results
show. The JSON-LD also names the letter's subjects (`about`, linked to Wikipedia)
and its alternate names. `data-release-version` and the
`release-version` comment always carry the date version.

The Open Graph and Twitter tags in `<head>` deliberately contain no version
string, so they need no automation and cannot go stale.

```
python3 scripts/update_version_metadata.py [--manifest PATH] [--check] [targets...]
```

`targets` defaults to `docs/index.html`. Passing `--check` reports files that
require updates without modifying them.

### `render_index_html.py`

Pre-renders `docs/letter.md` into HTML and replaces the content between the
render markers in `docs/index.html`. This keeps the site layout identical while
removing the need for client-side JavaScript rendering. Requires the Python
`markdown-it-py` package. It renders CommonMark, the dialect GitHub uses, so
lists nested with 2-3 spaces nest the same way on the site as on GitHub.

It also gives every heading an `id` and turns the letter's Table of Contents
into working links, so each section has a shareable URL
(`.../asi-letter/#paradox-clause`). Slugs follow GitHub's algorithm, so the same
anchor resolves on the site and on GitHub's rendering of `letter/*.md`.

Both are derived from the letter on every build and never stored, so the links
follow the document as it evolves -- no anchor map to maintain. Measured across
the existing 14 releases, 98% of anchors survive any given release unchanged. A
Table of Contents entry that matches no heading raises instead of rendering as
plain text, so a half-linked contents page cannot ship silently.

Other presentation steps, all derived on every build:

* **Cross-references.** A bold span becomes a link when its words exactly match
  a defined label (a bold label opening a paragraph, list item or table cell) or a
  heading. Patch notes are a record, so they never define a term. But a patch-note
  item that opens with a bold label (`- **Key rotation:** ...`) links to the rule
  of that name when exactly one rule matches, so new patch notes link themselves.
* **Labelled lines.** A paragraph in which every line starts with a bold label
  ending in `:` (the author block) is split into one paragraph per line.
* **Fingerprint.** The `Author key fingerprint:` value gets a line-break hint
  (`<wbr>`) between each 4-character group, so a narrow screen never breaks it
  inside a group.
* **Heading links.** Each `h2`–`h4` gets a `#` link that appears on hover. It is
  hidden from screen readers, since the heading itself is already a target.

None of these add or remove words: `check_site.py` compares the finished page
with the signed text.

```
python3 scripts/render_index_html.py [--index PATH] [--markdown PATH] [--check]
```

### `publish_latest_artifacts.py`

Copies the newest release's verification artifacts into `docs/` under names
that never change, so the published site is self-sufficient for verification
and no URL is version-pinned:

| stable path | source |
| --- | --- |
| `docs/letter.md.asc` | newest `letter/ASI-Letter-v*.md.asc` |
| `docs/letter.md.asc.ots` | matching `.asc.ots` proof |
| `docs/alice-asi-publickey.asc` | `keys/alice-asi-publickey.asc` |
| `docs/FINGERPRINT.txt` | `keys/FINGERPRINT` |
| `docs/releases.json` | `letter/RELEASES.json` |
| `scripts/asi-public.asc` | `keys/alice-asi-publickey.asc` |

Copies are byte-identical, so a published `.asc` hashes to exactly the
`sha256` and `sha512` recorded in the manifest. `*.asc` and `*.ots` are marked `-text` in
`.gitattributes` to keep that true through check-in.

The last row matters: `scripts/asi-public.asc` is the copy
`verify-clearsign.sh` imports. It was previously hand-maintained and had
drifted to an expired key export, so deriving it here prevents recurrence.

```
python3 scripts/publish_latest_artifacts.py [--letter-dir PATH] [--keys-dir PATH] [--docs-dir PATH] [--check]
```

### `gen_discovery.py`

Generates the site's discovery surfaces from a single table of canonical URLs,
so they cannot drift apart or go stale:

* `docs/sitemap.xml` — every published URL. The URLs that change with each
  release (the page, `letter.md`, `letter.md.asc`, `releases.json`) carry `lastmod`
  from the newest release in the manifest. The others (the key, the overview) omit
  it rather than claim a change date they don't have.
* `docs/llms.txt` — a structured index for automated readers, describing what
  the letter is, which file is authoritative, and how to verify it. It also
  points at the FIRST release and its Bitcoin anchor: the current release's
  timestamp only dates the current revision, so the original is what establishes
  when the work existed. Those two entries are absolute `raw.githubusercontent`
  URLs because Pages serves only `docs/`; a sitemap may list only URLs on its own
  host, so they are `llms.txt`-only by construction. It also names the latest
  release by its label and links GitHub's Atom feed of releases.
* `docs/.nojekyll` — makes Pages serve `docs/` verbatim rather than running it
  through Jekyll, which silently drops paths beginning with `.` or `_`.

```
python3 scripts/gen_discovery.py [--manifest PATH] [--docs-dir PATH] [--check]
```

### `gen_timestamp_footer.py`

Rebuilds the Bitcoin timestamp footer between the `<!-- OTS-START -->` /
`<!-- OTS-END -->` markers in `docs/index.html`.

```
python3 scripts/gen_timestamp_footer.py [--letter-dir PATH] [--index PATH] [--check]
```

It reads block heights from the committed `letter/*.asc.ots` files. The footer
used to be assembled with `printf` inside `ots-upgrade.yml` from a height read
out of a *second, independent* `ots upgrade` on a `/tmp` copy — two sources of
truth for one claim — so the page could disagree with the published proof.

Three details worth keeping:

* **"This version" is the release the page shows.** The release comes from
  `sync_docs_with_latest.discover_latest` (the rule that wrote `docs/letter.md`),
  and the block from that release's own `.md.asc.ots`. If the proof is missing
  (a failed stamp) or not yet in Bitcoin, the footer says pending. It never falls
  back to the newest proof that exists, which would put the previous release's
  block under the new letter. "The first release" is the oldest release; its line
  is left out while that release has no Bitcoin attestation.
* **No dependency on the opentimestamps client.** A Bitcoin attestation is a
  fixed 8-byte tag followed by two varints, so heights are read straight from the
  bytes. Verified to agree exactly with the library on every proof in the repo.
* **It reports the EARLIEST attestation, not the highest.** A proof may carry
  attestations from several calendars (the first release has four). The claim is
  "existed prior to this block", so the earliest is the tightest true statement.
  The old `.github/scripts/extract_block_height.py` (since removed) reported the
  highest — still true, but weaker.

### `check_site.py`

The last stage, and read-only. `release.py --check` proves only that each stage
would regenerate its output identically, which passes by construction in the job
that just regenerated everything. This check looks at the finished site:

1. The letter on `docs/index.html` has exactly the words of `docs/letter.md`, in
   order. It strips Markdown syntax from the source and tags from the page, then
   compares words. It deliberately does not use `markdown-it-py`: a library change
   would alter both sides alike and pass unnoticed.
2. The only site chrome inside the letter is the button bar after the sign-off, and
   the sign-off is present.
3. Each generated marker appears exactly once, and the version markers and title
   name the newest release.
4. Every in-page link (`#...`) resolves, and no `id` repeats.
5. Every Table of Contents entry is a link.
6. `docs/overview.html` says what `docs/overview.md` says, and its JSON-LD
   fingerprint matches `keys/FINGERPRINT`.
7. Neither page writes a non-void element as `<a ... />`. A browser reads that as
   a tag that never closes, which hides the text after it.
8. The newest release by date is the letter's "Most recent", which the letter
   defines as the release whose newest patch-notes entry carries the highest
   version. Every script picks the newest release by date, so this keeps the two
   the same:
   * every `letter/ASI-Letter-v*.md` is named `ASI-Letter-vYYYY.MM.DD.md`,
     zero-padded (some scripts read looser names, which the manifest skips);
   * the newest release's first entry under `## Patch notes` is
     `### vX.Y.Z (YYYY-MM-DD)`, dated as its file name, and `RELEASES.json` gives
     it that label;
   * its `**Version:**` line names the same version (v1.3.2's said v1.3.1);
   * no other entry in its patch notes uses that version;
   * that version is higher, compared as numbers (v1.10.0 comes after v1.9.0),
     than every earlier release's version: each release's own newest entry, or
     its `RELEASES.json` label when it has no entry of its own. (Comparing only
     with the previous release would let two low releases in a row through.)

   Only the newest release is checked, so the patch notes may still leave out
   older releases. A failure stops the build before the commit and the deploy. A
   signed release can't be edited: fix the draft and sign a corrected release in
   its place.
9. `docs/letter.md` and `docs/letter.md.asc` have the SHA-512 that
   `RELEASES.json` records for its newest release. Stages 1, 2 and 5 each pick the
   newest release on their own; this check makes them agree.

```
python3 scripts/check_site.py
python3 scripts/check_site.py --draft drafts/<draft>.md
```

`--check` is accepted, and ignored, so `release.py` can run every stage the same
way. `--draft` runs only check 8, on an unsigned draft taken as the next release
and dated by its first patch-notes entry, so a label mistake is caught before
signing. It is for local use; CI never passes it.

### `requirements.txt`

Exact versions of the packages CI installs (`markdown-it-py` and the
OpenTimestamps client, with their dependencies). They were taken from a passing CI
run. Upgrading is a deliberate edit, followed by a run of the full pipeline.

## Signing and verification helpers

### `sign-and-export.sh`

Minimal wrapper around `gpg --clearsign` that accepts a key ID/fingerprint and a
Markdown letter, producing `<letter>.asc` beside the input. Intended for release
managers who prefer not to remember the exact GnuPG flags.

### `verify-clearsign.sh`

Verifies every `letter/*.asc` against the fingerprint in `keys/FINGERPRINT`, by
parsing GnuPG's machine-readable `--status-fd` output rather than trusting its
exit status. This is the same entrypoint the CI job uses. It fails when:

* the signature is `BADSIG`, `ERRSIG`, `NO_PUBKEY`, `EXPKEYSIG` or `REVKEYSIG`;
* there is no `VALIDSIG` naming the trusted **primary** key — it previously
  checked only that the fingerprint *existed* in the keyring, so a good signature
  from any other imported key passed;
* the `.asc` carries text outside the armored block, which GnuPG ignores but a
  human reader would see as though it were signed;
* no `.asc` files were found at all, which used to pass vacuously;
* the signing key has expired. `gpg --verify` returns 0 for a good signature from
  an expired key and only prints `[expired]`, which is why the key lapsing on
  2026-09-15 went unnoticed. The script also warns within `EXPIRY_WARN_DAYS`
  (default 30) of expiry.

It then runs `check_signed_payload.py` to confirm each `.md` really is the text
its `.asc` signed, and `check_ots_digest.py` to confirm each `.asc.ots` timestamps
the `.asc`'s current bytes.

`scripts/asi-public.asc` is generated by `publish_latest_artifacts.py` from
`keys/alice-asi-publickey.asc`. Do not edit it by hand: this script imports it.
CI imports the key from `keys/` first, so a stale copy misleads only a run of this
script on its own.

### `check_signed_payload.py`

Confirms each `letter/*.md` is the text embedded in its `letter/*.md.asc`.

```
python3 scripts/check_signed_payload.py [--letter-dir PATH] [--gpg BIN] [--no-fingerprint-check]
```

`gpg --verify` validates only the text *inside* the clear-signature and never
reads the sibling `.md`, so a `.md` could drift from the document it is paired
with while every signature check still passed — and
`letter/ASI-Letter-v2025.09.14.md` had already drifted on 18 lines.

Two details matter if you change this:

* **The comparison must stay canonicalized.** RFC 4880 ignores exactly trailing
  SPACE/TAB per line and the final line terminator. Nothing else. A raw `cmp`
  false-positives on 7 of the 14 existing releases (this letter uses trailing
  double-spaces as Markdown hard breaks); `str.rstrip()` would over-normalize and
  strip Unicode whitespace that *is* signed.
* **The signature must be checked here too.** GnuPG writes the cleartext before
  it evaluates the signature, so a forged signature still produces output. The
  script requires a good `VALIDSIG` bound to `keys/FINGERPRINT`.

## OpenTimestamps utilities

### `check_ots_digest.py`

Confirms each `letter/*.asc.ots` timestamps the exact bytes of its `.asc`.

```
python3 scripts/check_ots_digest.py [--letter-dir PATH]
```

A proof opens with the SHA-256 of the file it was made for. `release.yml` stamps
an `.asc` only when it has no `.ots`, so re-uploading a corrected `.asc` under the
same name kept the proof of the earlier upload. That happened to v1.3.0
(`ASI-Letter-v2026.03.14`): its proof covered an upload that a later one on the
same day replaced, and nothing noticed until 2026-09-25.

A missing proof passes, with a note, because `release.yml` runs this check before
it stamps. A proof of different bytes fails rather than being restamped
automatically: for an old release, restamping moves its timestamp to today, and
that should be a decision. To fix a failure, replace the proof with one of the
current file, or restore the bytes the proof covers. Deleting the stale proof is
enough for any release: the release workflow then stamps the current file and
upgrades the new proof once Bitcoin confirms it, as it does every pending proof.
For an older release, though, that restamps it with today's date, which moves its
timestamp. A replacement pushed by hand no longer needs `ots upgrade` first.

### `proof_status.py`

Lists the proofs that still need work: each `letter/ASI-Letter-v*.md.asc` with no
`.asc.ots` (`--missing`) and each proof with no Bitcoin attestation yet
(`--pending`); with neither flag, both. One path per line, relative to the
repository root, oldest release first; nothing when there is no work. Read-only
and offline; exits 0 whether or not there is work.

```
python3 scripts/proof_status.py [--missing] [--pending] [--letter-dir PATH]
```

`release.yml` uses it twice. The "Anything to do?" step skips a scheduled run
only when it prints nothing, and the build runs `ots upgrade` on each `--pending`
proof, one call per proof (given several files, the client stops at the first
incomplete one). The workflow used to upgrade only the newest release's proof,
so an older proof still pending when a newer release arrived would never have
confirmed.

Two details worth keeping:

* **"Pending" means no Bitcoin attestation.** It is the footer's definition
  (`gen_timestamp_footer.block_heights()` finds no block), which is also what
  `ots upgrade` treats as incomplete. Committed proofs keep their calendars'
  pending attestations beside the Bitcoin one, so looking for those would
  upgrade every proof forever.
* **It runs on Python 3.12.** The "Anything to do?" step runs before
  `actions/setup-python`, on the runner's own `python3` (3.12 on ubuntu-24.04).
  This script and what it imports (`gen_timestamp_footer.py`,
  `sync_docs_with_latest.py`) must stay 3.12-compatible.
  `tests/test_proof_status.py` parses them as 3.12, and `verify-releases.yml`
  runs the tests on that same `python3`.

### `find_latest_ots.py`

Locates the newest `.ots` proof in a directory and prints several helpful
outputs (`latest`, `basename`, `noext`, and `version`). No workflow uses it any
more (`release.yml` stamps and upgrades proofs itself); it remains a handy local
tool for inspecting proofs.

## Announcing and archiving

### `ping_indexnow.py`

Tells search engines (through IndexNow: Bing, Yandex and others, not Google) that the
pages in `docs/sitemap.xml` are updated. `release.yml` runs it after the deploy. It
finds the site's key by looking for the `docs/*.txt` file whose name equals its
contents. An unreachable search engine is not a failure. A rejected key or URL list
exits 1, but `release.yml` stays green, so look in the `announce` log.

```
python3 scripts/ping_indexnow.py [--docs-dir PATH] [--dry-run]
```

### `archive_release.py`

Submits the repository to Software Heritage and the pages in `docs/sitemap.xml` to the
Wayback Machine, which needs the repository secrets `IA_ACCESS_KEY` and
`IA_SECRET_KEY`. `archive-release.yml` runs it. It never fails the build. If the Wayback
Machine blocks the machine, it reports `blocked=true` and the workflow tries again on a
new one with `--wayback-only`. CLAUDE.md's **Archiving** section has the reasons.

```
python3 scripts/archive_release.py [--docs-dir PATH] [--dry-run] [--wayback-only]
```

## Make integration

A convenience `release` target is provided so contributors can run the whole
pipeline via `make`:

```
make release
```

This is equivalent to invoking `python3 scripts/release.py` directly.

## Validation and automation workflows

GitHub Actions keeps the repository healthy and the published site current:

* **`release.yml`** (push to `letter/**`, `keys/**`, `scripts/**`, `docs/**` or
  `.github/scripts/**` on `main`; hourly via `scheduled.yml`; manual): one pass from change
  to live site. The `build` job timestamps any new `.asc`, upgrades every proof
  that is still pending, runs `release.py`, checks it with `--check` and
  `assert_generated_paths.sh`, and makes **one** commit tagged `[release-auto]`.
  The `deploy` job publishes `docs/` to GitHub Pages (source: GitHub Actions).
  After that, `github-release` refreshes the GitHub Release (when the manifest,
  a proof or the key changed), `announce` pings IndexNow, and `archive` submits
  to Software Heritage and the Wayback Machine. The hourly run exits in seconds
  once every proof carries its Bitcoin attestation.
* **`verify-releases.yml`** (push/PR, any branch): runs
  `scripts/verify-clearsign.sh` to ensure every committed clear-signed letter
  validates against the trusted fingerprint, then the regression tests in
  `tests/` on the runner's own `python3`.
* **`auto-release-latest-letter.yml`** (called by `release.yml`; push to
  `README.md`/licenses; manual): publishes the GitHub Release.
* **`archive-release.yml`** (called by `release.yml`; weekly via `scheduled.yml`;
  manual): public archive submissions. Takes about 5 to 8 minutes. If the Wayback Machine
  blocks the runner, up to three retry jobs each try again on a new one.
* **`scheduled.yml`** (the repo's only schedule): hourly proof check and weekly
  archive. Kept apart from `release.yml` because GitHub disables a scheduled
  workflow after 60 idle days; `release.yml` re-enables it on every push.
* **`sync-readme-fingerprint.yml`** (push to `keys/FINGERPRINT` or manual):
  normalizes the fingerprint string and patches `README.md` so the published
  trust anchor always mirrors the canonical value.

Only `release.yml`'s `build` job (and `sync-readme-fingerprint.yml`) change
`main`; they share the concurrency group `letter-artifacts-main`, so one run
mutates the tree at a time. Bot commits are pushed with `GITHUB_TOKEN` and start
no further workflows, so the release workflow deploys the site and calls the
Release and archive workflows itself.
