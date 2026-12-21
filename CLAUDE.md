# CLAUDE.md — AI Assistant Guide for `asi-letter`

## Repository purpose

This repository is the canonical source for Alice Sabrina Ivy's signed "Letter to ASI" releases. It maintains:
- Versioned signed Markdown releases with OpenPGP clear-signatures (`letter/`)
- OpenTimestamps (OTS) Bitcoin-anchored proofs for each signature (`letter/*.asc.ots`)
- A static site published via GitHub Pages (`docs/`)
- Automation scripts and CI workflows that keep everything synchronized

The primary workflow is: **new letter → sign → stamp OTS proof → regenerate manifest → sync docs → publish**.

---

## Working with Alice

These rules come from Alice's Claude project instructions and apply to every session in this repository.

### Role and tone
- You are helping Alice Sabrina Ivy refine and operationalize a living "Letter to ASI" and related protocols (dignity, consent, reversibility).
- Be concise, and cite facts when browsing. Flag risks, prefer reversible options, and ask or pause when uncertain.
- Maintain versioning language and continuity checks. Keep the tone precise, humane and sovereign.

### Approval before edits
- Show Alice the exact proposed changes (diff/patch) and ask for authorization before applying edits. She does not need publishing instructions or instructions on how to apply a patch.
- Include proposed additions or changes to the patch notes (the `## Patch notes` section of the letter) for the version being worked on.

### Letter drafts and versioning
- Leave version numbers in the ASI Letter draft unchanged unless Alice explicitly says to change them. Treat edits as ongoing draft work until she decides it is ready to publish.
- The most recently authorized draft is the current working copy. The exception: if Alice uploads a newer file after that authorization, the newest upload supersedes it unless she says otherwise.

### Commands for Alice to run
- When giving Alice commands to run herself, write them for Windows PowerShell in code blocks she can copy, and explain outside each code block what it does.
- Label each set of instructions 1, 2, 3, and so on, and restart the numbering when a new set of PowerShell instructions is given.

### Releases
- Alice uploads final letter releases (`letter/*.md` + `.md.asc`) to GitHub herself, through the web UI. Prepare drafts in `drafts/`, which the pipeline ignores. Never commit or push anything under `letter/`. When she asks, Claude may run her signing command. Her secret key is only in the native GnuPG (`C:\Program Files (x86)\GnuPG\bin\gpg.exe`); the `gpg` on Git Bash's PATH has no secret key.
- Alice wants the release automation fast and streamlined: one pass per release, no redundant runs, and no minutes spent waiting on other workflows.

### Git and GitHub
- All GitHub pushes go to the `main` branch unless specified otherwise.
- The project's GitHub page is <https://github.com/Alice-Sabrina-Ivy/asi-letter>.

### Key trust
- For now, GitHub is the single canonical signal for the letter's author key and fingerprint. Alice wants to revisit later whether to add independent-signal cross-checks in case GitHub is compromised.

---

## Directory structure

```
asi-letter/
├── letter/           # Signed releases, OTS proofs, and RELEASES.json manifest
├── docs/             # Static site assets (index.html, letter.md, robots.txt, sitemap)
├── keys/             # Trusted fingerprint and public key material
├── scripts/          # Release, verification, and OTS automation scripts
├── tests/            # Regression tests (stdlib unittest, temporary fixtures)
├── .github/
│   ├── workflows/    # GitHub Actions CI/CD workflows
│   └── scripts/      # CI helpers (generated-paths list and its guard)
├── Makefile          # Single `release` target → calls scripts/release.py
├── README.md         # User-facing verification instructions
├── AGENTS.md         # AI/Codex guide (root-level, also nested per-directory)
└── CLAUDE.md         # This file
```

### `letter/`
- `ASI-Letter-vYYYY.MM.DD.md` — canonical Markdown content
- `ASI-Letter-vYYYY.MM.DD.md.asc` — OpenPGP clear-signed release (immutable)
- `ASI-Letter-vYYYY.MM.DD.md.asc.ots` — OpenTimestamps Bitcoin proof (updated by OTS workflows)
- `RELEASES.json` — machine-generated manifest (schema `asi-letter/releases#2`); do not edit manually

### `docs/`
- `index.html` — static site entry point with automation-maintained release markers.
  The hand-maintained parts are the CSS and head, the page intro (`<div class="page-intro">`:
  title, byline, license) just before `<!-- render-letter:start -->`, and the
  cross-reference hover-preview `<script>` after `<!-- OTS-END -->`. The intro is part
  of the article's text so that every copy of the page (reader mode, a saved page, an
  extracted copy) names the work and its author; it says it is not part of the signed
  letter. Keep it a `<div>` inside the `<article>` and keep header/footer/nav/byline
  out of its class names: common extractors (trafilatura in precision mode, as FineWeb
  runs it; resiliparse) drop such elements. Its wording must keep the letter's own rule
  that only a release that verifies is authoritative.
- `CITATION.cff` (repo root) — citation metadata for GitHub's "Cite this repository"
  (and Zenodo, if it is ever used). Its abstract repeats the description in
  `gen_discovery.py`; update both together. It names one license (CC-BY-4.0): CFF
  reads a list of licenses as "any of", which would offer the letter under MIT.
- `letter.md` — copy of latest signed Markdown; generated by `sync_docs_with_latest.py`
- `overview.html` — the explainer page, maintained by hand from `overview.md`.
  `check_site.py` fails the build if the two disagree (the page once kept a stale
  paragraph for weeks).
- `404.html`, `favicon.svg` — hand-maintained. Pages serves `404.html` for any
  missing path, so its links are absolute (`/asi-letter/...`).
- `assets/` — images and other static assets

### `keys/`
- `FINGERPRINT` — 40-char uppercase hex, no spaces: `2C101FA70F42F93052F82FC755387365B7949796`
- `alice-asi-publickey.asc` — exported OpenPGP public key matching fingerprint

### `scripts/`
See [scripts/README.md](scripts/README.md) for full documentation.

---

## Key commands

### Validate everything (dry-run, no writes)
```sh
python3 scripts/release.py --check
bash scripts/verify-clearsign.sh
python3 -m unittest discover -s tests -v
```

### Full release pipeline (regenerates all derived artifacts)
```sh
python3 scripts/release.py
# or equivalently:
make release
```

The pipeline runs these stages in order, stopping on first failure:
1. `sync_docs_with_latest.py` — copy newest `.md` release to `docs/letter.md`
2. `gen_releases_manifest.py` — rebuild `letter/RELEASES.json`
3. `update_version_metadata.py` — patch release markers in `docs/index.html`
4. `render_index_html.py` — pre-render `docs/letter.md` into `docs/index.html`
5. `publish_latest_artifacts.py` — copy signature, OTS proof, key, fingerprint and manifest into `docs/` under stable names
6. `gen_discovery.py` — regenerate `docs/sitemap.xml`, `docs/llms.txt`, `docs/.nojekyll`
7. `gen_timestamp_footer.py` — rebuild the Bitcoin timestamp footer in `docs/index.html`
8. `check_site.py` — read-only check of the finished site. It confirms that the page
   shows exactly the words of the signed letter, that its markers, in-page links and
   Table of Contents hold, and that `overview.html` matches `overview.md`. It also
   confirms that the newest release by date is the letter's "Most recent" (highest
   version): its first patch-notes entry is `### vX.Y.Z (YYYY-MM-DD)` with the file's
   date, its `**Version:**` line matches, and the version is higher than the previous
   release's. Last, it confirms that `docs/letter.md` and `docs/letter.md.asc` are the
   manifest's newest release (SHA-512)

Individual stages can be skipped with `--skip-sync`, `--skip-manifest`, `--skip-metadata`, `--skip-render`, `--skip-artifacts`, `--skip-discovery`, `--skip-timestamp`, `--skip-site-check`.

`release.py --check` alone proves only that each stage would regenerate its output
identically, which passes by construction in the job that just regenerated
everything. Stage 8 is the one that looks at the result.

> **Windows note:** `release.py` prints a `→` and dies with `UnicodeEncodeError`
> under the default cp1252 console encoding. Run it with `PYTHONUTF8=1` set.

### Individual script reference

| Command | Purpose |
|---|---|
| `python3 scripts/sync_docs_with_latest.py [--check]` | Sync `docs/letter.md` with newest signed release |
| `python3 scripts/gen_releases_manifest.py [--check]` | Regenerate `letter/RELEASES.json` |
| `python3 scripts/update_version_metadata.py [--check] [targets...]` | Refresh version markers in `docs/index.html` |
| `python3 scripts/render_index_html.py [--check]` | Pre-render letter Markdown into `docs/index.html` |
| `python3 scripts/publish_latest_artifacts.py [--check]` | Publish signature/proof/key/manifest to `docs/` under stable names |
| `python3 scripts/gen_discovery.py [--check]` | Regenerate `docs/sitemap.xml`, `docs/llms.txt`, `docs/.nojekyll` |
| `python3 scripts/gen_timestamp_footer.py [--check]` | Rebuild the Bitcoin timestamp footer between the `OTS-START/END` markers |
| `python3 scripts/check_site.py [--draft PATH]` | Check the finished site (read-only): the page shows exactly the signed words; markers, in-page links and the Table of Contents hold; `overview.html` matches `overview.md`; the newest release's label, date and `**Version:**` line agree and its version is the highest; `docs/letter.md` and `.asc` are the manifest's newest. `--draft drafts/<file>.md` checks only the label of an unsigned draft, before Alice signs it (local only) |
| `python3 scripts/ping_indexnow.py [--dry-run]` | Announce updated URLs to search engines (run by CI after a release commit) |
| `python3 scripts/archive_release.py [--dry-run]` | Submit repo + site to public archives (run by CI on new letters and weekly) |
| `python3 scripts/find_latest_ots.py <dir>` | Output info about the newest `.ots` proof |
| `python3 scripts/proof_status.py [--missing] [--pending]` | List releases with no proof and proofs with no Bitcoin attestation yet, oldest first: what `release.yml` stamps and upgrades (read-only, offline) |
| `bash scripts/verify-clearsign.sh` | Verify all `letter/*.asc` against `keys/FINGERPRINT` (binds to the key, rejects expired/revoked, checks payloads and proof digests) |
| `python3 scripts/check_signed_payload.py` | Verify each `letter/*.md` is the text its `.asc` actually signed |
| `python3 scripts/check_ots_digest.py` | Verify each `letter/*.asc.ots` timestamps its `.asc`'s current bytes (a re-uploaded `.asc` keeps its old proof otherwise) |
| `bash scripts/sign-and-export.sh <key> <file>` | Clear-sign a Markdown letter with GPG |

---

## Development conventions

### File naming
- Releases: `ASI-Letter-vYYYY.MM.DD.md` with matching `.asc` and `.asc.ots` — never rename these.
- Each `.asc` must have a corresponding `.asc.ots` before a release is considered complete.

### What is immutable
- `letter/*.asc` — signed releases; altering them breaks signature verification.
- `letter/*.asc.ots` — OTS proofs; only updated by OTS upgrade workflows, never by hand.
- `keys/FINGERPRINT` and `keys/alice-asi-publickey.asc` — only change on key rotation.

### What is generated (do not edit manually)
- `docs/letter.md` — regenerated by `sync_docs_with_latest.py`
- `docs/index.html` release markers (title, `data-release-version`, `<!-- release-version -->` comment, footer OTS status)
- `docs/index.html` structured data between `<!-- structured-data:start/end -->` — regenerated by `update_version_metadata.py`
- `letter/RELEASES.json` — regenerated by `gen_releases_manifest.py`
- `docs/letter.md.asc`, `docs/letter.md.asc.ots`, `docs/alice-asi-publickey.asc`,
  `docs/FINGERPRINT.txt`, `docs/releases.json`, **and `scripts/asi-public.asc`** —
  regenerated by `publish_latest_artifacts.py`
- `docs/sitemap.xml`, `docs/llms.txt`, `docs/.nojekyll` — regenerated by `gen_discovery.py`
- `docs/index.html` timestamp footer between `<!-- OTS-START -->` / `<!-- OTS-END -->` — regenerated by `gen_timestamp_footer.py` (no longer written by `ots-upgrade.yml`)

### Line endings (`.gitattributes`)
`.gitattributes` must **not** carry a UTF-8 BOM. A BOM makes git ignore the
first rule (`* text=auto eol=lf`); Git for Windows sets `core.autocrlf=true` in
its *system* config, so every text file then checks out with CRLF and the
working tree stops byte-matching the canonical blobs. Because
`gen_releases_manifest.py` hashes working-tree bytes, running the pipeline in
that state rewrites every `size` and `sha256` in `RELEASES.json` to CRLF values
that match nothing CI produces.

`*.asc` and `*.ots` are marked `-text` so cryptographic artifacts round-trip
byte for byte and keep matching their recorded hashes.

Sanity check — these must agree:
```sh
git show HEAD:letter/ASI-Letter-v2026.07.24.md | wc -c
wc -c < letter/ASI-Letter-v2026.07.24.md
```
(`letter/ASI-Letter-v2025.11.20.md` genuinely contains CRLF in its blob, from a
GitHub web upload. It is self-consistent and must be left alone.)

### The .md must be the text that was signed

`gpg --verify` on a clear-signed file validates the text embedded *inside* the
`.asc`; it never reads the sibling `.md`. So a `.md` can drift from the document
it is paired with and every signature check still passes, while `docs/letter.md`,
`docs/index.html`, the GitHub Release asset and the `sha256` in `RELEASES.json`
all follow the drifted file.

This already happened: `letter/ASI-Letter-v2025.09.14.md` diverged from its signed
payload on 18 lines (the file kept clearsign dash-escaping, `- ---`, where the
signed text has `---`), i.e. it was a transcript copied out of the `.asc`. It has
been restored from the signed payload.

`scripts/check_signed_payload.py` now enforces this, and `verify-clearsign.sh`
runs it. **The comparison must be canonicalized**: RFC 4880 clear-signing strips
per-line trailing whitespace and normalizes the final newline, and this letter
uses trailing double-spaces as Markdown hard breaks, so a raw `cmp` reports a
false difference on 7 of the 14 existing releases. The `.asc` is authoritative:
correct the `.md` to match it, never the reverse.

### Release workflow (single pass)

`release.yml` takes every change to the letter, keys, scripts or site from push to
live site in one run. Alice asked for this redesign on 2026-09-25. It replaced
`ots-stamp-letter-asc`, `releases-manifest`, `ots-upgrade` and `ots-verify-upgrade`,
which chained through `workflow_run` hops. That design committed three times per
release, triggered three Pages deploys, and spent minutes waiting on itself.

The jobs, in order:
1. **`build`** stamps any `.asc` without an `.ots` and upgrades **every** proof
   still without a Bitcoin attestation (`scripts/proof_status.py` lists them),
   not just the newest release's. It runs `release.py`, then `--check`, then
   `assert_generated_paths.sh`. It makes ONE commit tagged `[release-auto]`, and
   packages `docs/` (minus `AGENTS.md`) for Pages. Before any of that, it runs
   `verify-clearsign.sh`: every letter must be signed by the trusted, unexpired key
   and match its signed payload, or nothing publishes. A failed stamp (calendar
   outage) does not block publishing: the letter goes out with its proof pending
   (`"ots": null`), and the next run retries.
2. **`deploy`** runs `actions/deploy-pages`. The Pages source has been "GitHub
   Actions" since 2026-09-25.
3. **After the deploy**, three jobs run, so search engines and the Wayback
   Machine see the new site, not the old one:
   - `github-release` calls `auto-release-latest-letter.yml` when the manifest, a
     proof or the public key changed;
   - `announce` pings IndexNow;
   - `archive` calls `archive-release.yml`.

If `deploy` fails after the bot commit, the site catches up at the next push that runs
`release.yml` or the next proof upgrade (for a new letter, usually within hours). To
publish sooner, use "Re-run failed jobs" on that run within a day, unless something newer
has deployed: a re-run publishes its own, older package. After a day the package has
expired: run `release.yml` by hand with `deploy` ticked, then
`auto-release-latest-letter.yml` and `archive-release.yml`.

Rules that keep this safe:
- **Only one job changes `main`.** `build` holds the job-level concurrency group
  `letter-artifacts-main`, which `sync-readme-fingerprint.yml` shares. Both use
  `queue: max`, so pending runs wait their turn instead of replacing each other.
  By default GitHub keeps one pending run per group, and a replaced push run
  could lose its deploy. The `pages`, `auto-release-main` and
  `archive-release-main` groups queue the same way.
- **Bot pushes don't trigger workflows.** Commits are pushed with `GITHUB_TOKEN`,
  which starts no push workflows. So `release.yml` deploys the site and calls the
  Release and archive workflows itself, with no `workflow_run` chains and no
  Pages waits. The `[release-auto]` guard keeps it loop-free if the token ever
  changes.
- **The schedule lives in `scheduled.yml`, never in `release.yml`.** In a public
  repo GitHub disables a scheduled workflow after 60 days without activity, and a
  disabled workflow runs on no trigger at all, push included. Keeping the crons
  in a separate caller means a lapse can only pause the hourly proof check and the
  weekly archive. It can never stop publishing. `release.yml` re-enables
  `scheduled.yml` on every push. The proof check exits in seconds once every
  proof is attested. GitHub runs schedules best-effort, often hours apart.
- **The early exit runs on the runner's own Python.** The "Anything to do?" step
  runs before `actions/setup-python`, on ubuntu-24.04's `python3` (3.12), so an
  hourly run with nothing to do stays fast. `scripts/proof_status.py` and what it
  imports (`gen_timestamp_footer.py`, `sync_docs_with_latest.py`) must stay
  3.12-compatible. `tests/test_proof_status.py` parses them as 3.12, and
  `verify-releases.yml` runs the tests on that same `python3`.
- **`ots upgrade` leaves a `<proof>.bak`** whenever it changes a proof. The build
  deletes it, and `.gitignore` ignores `*.ots.bak`. Otherwise the generated-paths
  guard would reject it and block every upgrade.
- **Keep one committing job.** Don't reintroduce per-step workflows that each
  commit: every extra commit is another Pages deploy and another run in the queue.

### Committing generated artifacts in CI

Any workflow that runs `scripts/release.py` and commits the result **must** take
its path list from `.github/scripts/generated_paths.sh` rather than hardcoding
one, and **must** run `.github/scripts/assert_generated_paths.sh --baseline <snapshot>`
straight afterwards.

In this repo that workflow is `release.yml`, which also commits the proofs it stamps or
upgrades (`letter/*.ots`, passed to the guard as an extra allowed pattern).

`releases-manifest.yml` and `ots-upgrade.yml` (both since replaced) previously hardcoded a short
list (`letter/RELEASES.json docs/letter.md docs/index.html`). Everything else the
pipeline produced was regenerated in CI and then discarded at the commit step. On
a new release that meant `docs/letter.md` advanced while `docs/letter.md.asc`
did not — the site would serve the new letter text alongside the **previous**
release's signature, and `docs/releases.json`, `sitemap.xml` and `llms.txt` would
freeze. Worse, the dirty check tested only those three paths, so a change
confined to the others skipped the commit entirely.

This is invisible without the guard: `release.py --check` passes, because the
same job just regenerated everything. Nothing fails; the published copies simply
stop moving.

### Archiving

`archive-release.yml` keeps the public archives current so the letter does not
depend on this GitHub account surviving.

* **Software Heritage** takes anonymous submissions (10/hour) and needs no
  credentials, so it always runs.
* **The Wayback Machine refuses anonymous Save Page Now requests** — HTTP 500
  even from a real browser, so the step uses archive.org S3-style keys, stored as
  repository secrets `IA_ACCESS_KEY` and `IA_SECRET_KEY` (added 2026-09-18). It
  submits the sitemap URLs only, without outlinks. If the secrets are ever removed,
  the step reports that it was skipped, and why.
* **The Wayback Machine also blocks busy addresses**, and GitHub's runners share
  theirs, so some start out blocked, for over 17 minutes on 2026-12-16. The step keeps
  one connection open and waits 2 minutes once if refused. If it is still blocked it
  sets `blocked=true`, and `archive-release.yml` tries again in a new job, which gets a
  new machine (`retry-1` to `retry-3`). Waiting longer on a blocked machine did not help.
  A new one may be free, but two in a row have been blocked too, hence up to four.
* **"Saved" means a copy made during that run** (for a retry job, within the last hour,
  so possibly by an earlier run). For a page submitted twice in a day, Save Page Now's
  status keeps repeating the first result, so the step also looks in the Wayback
  Machine's index. That lists a changed page within minutes, but an unchanged one often
  much later or never, so "not confirmed" is normal for unchanged pages on a day's second
  run. Save Page Now also won't copy a page again within an hour.
* **archive.today is not attempted**: it sits behind an interactive bot wall that
  cannot be solved from CI. It has to be submitted by hand.

Archive failures never fail the build — an archive being down is not a reason to
fail a release, and the weekly run will retry.

### Search discovery

`docs/<key>.txt` is the IndexNow ownership credential. Its **name without `.txt`
must equal its contents** — `ping_indexnow.py` finds it by that property, so there
is no second copy to drift. The key is public by design; it is not a secret.

Do not add it to `docs/sitemap.xml` or `RESOURCES` in `gen_discovery.py`.

Rotating it means deleting the old file and creating a new self-matching one; the
script needs no change.

### Hash algorithm
Alice wants SHA-512 for anything new that names or checks a file by hash (her
2026-09-25 decision). SHA-256 stays only where OpenTimestamps requires it: each
`.asc.ots` commits to the `.asc`'s SHA-256, and Sealed Order IDs are defined by the
SHA-256 their proof records. `RELEASES.json` carries both `sha256` and `sha512`
per file. SHA-256 is kept for compatibility and because v1.4.1 still accepts it for
releases published before v1.4.1.

### Fingerprint format
`FINGERPRINT` must be 40 uppercase hex characters, **no spaces**. The `sync-readme-fingerprint.yml` workflow auto-syncs the spaced display form in `README.md` from this file.

### Editor settings (`.editorconfig`)
- UTF-8 encoding, LF line endings, final newline, no trailing whitespace
- Markdown: 2-space indent

---

## CI / GitHub Actions workflows

GitHub Pages deploys from GitHub Actions (since 2026-09-25). `release.yml`'s `deploy`
job is the only thing that updates the live site. See **Release workflow (single pass)**.

| Workflow | Trigger | What it does |
|---|---|---|
| `release.yml` | push to `main` on `letter/**`, `keys/**`, `scripts/**`, `docs/**`, `.github/scripts/**` or itself; called by `scheduled.yml`; manual (optional forced deploy) | Stamps and upgrades proofs, runs `release.py`, makes one commit tagged `[release-auto]`, deploys Pages, then updates the GitHub Release, pings IndexNow and archives |
| `scheduled.yml` | hourly (proof check); weekly (archive) | The repo's only schedule. Calls `release.yml` and `archive-release.yml`, and is re-enabled by every push (see **Release workflow (single pass)**) |
| `verify-releases.yml` | push / PR (any branch) | Runs `verify-clearsign.sh` — safety net for signature integrity — and the regression tests in `tests/` |
| `auto-release-latest-letter.yml` | called by `release.yml`; push to `README.md`/licenses; manual | Creates/updates the GitHub Release tagged as "latest". Publishes only when `RELEASES.json`'s newest entry matches the newest letter on disk **and** carries an `.ots` proof |
| `archive-release.yml` | called by `release.yml` after a deploy that changed the letter or its proof; weekly via `scheduled.yml`; manual | Submits the repo to Software Heritage and (with credentials) the site to the Wayback Machine. Failures show as warnings, never fail the build |
| `sync-readme-fingerprint.yml` | push to `keys/FINGERPRINT`, manual | Normalizes fingerprint and patches `README.md` |

All jobs run on `ubuntu-24.04`. The runner is pinned because `ubuntu-latest` moves to Ubuntu 26 from 2026-10-19.

### Auto-commit convention
Automated commits include tags in their messages to prevent re-triggering loops:
- `[release-auto]` — `release.yml`'s commit; its `build` job skips pushes whose head commit carries it
- `[skip ci]` — `sync-readme-fingerprint.yml`'s README commit
- Check each workflow's `if:` conditions before modifying commit message formats.

---

## Safe vs. risky edits

### Safe
- Editing `README.md`, `CLAUDE.md`, `AGENTS.md` files
- Adding unsigned drafts under `drafts/` (never under `letter/`: a letter there without its `.asc` stops every pipeline run)
- Modifying `scripts/` logic (run `--check` after)
- Updating `docs/assets/`
- Editing CI workflow logic (keep one committing job and its concurrency group; see **Release workflow (single pass)**)

### Requires care
- `docs/index.html` layout — avoid breaking automation markers (`<!-- release-version -->`, `data-release-version`, render markers, `structured-data` markers)
- `.github/workflows/` — preserve the single committing job, its concurrency group, the Pages permissions (`pages: write`, `id-token: write`, environment `github-pages`), and the `[release-auto]` guard

### Do not modify without intentional release process
- Any `letter/*.asc` or `letter/*.asc.ots` file
- `keys/FINGERPRINT` or `keys/alice-asi-publickey.asc`
- `letter/RELEASES.json` (regenerate via scripts instead)

---

## Dependencies

| Tool | Used by | Notes |
|---|---|---|
| Python 3 | All scripts | Standard library only, except `render_index_html.py` needs the `markdown-it-py` package. CI pins Python `3.14` |
| GnuPG (`gpg`) | `verify-clearsign.sh`, `sign-and-export.sh`, CI | Must be installed for signing/verification |
| OpenTimestamps client (`ots`) | `release.yml` | `pipx install opentimestamps-client` or `pip install opentimestamps-client` |

CI installs exact versions from `scripts/requirements.txt`, including transitive
dependencies. A new `markdown-it-py` could otherwise change the rendered page
silently. To upgrade, change the pins deliberately and check that the site still
passes `check_site.py`.
| `jq` | `auto-release-latest-letter.yml` | JSON parsing in shell |
| GitHub CLI (`gh`) | `auto-release-latest-letter.yml` | Publishing GitHub Releases |

---

## Verification quick reference (for humans and AI)

```sh
# Import the signing key
gpg --import keys/alice-asi-publickey.asc

# Confirm fingerprint matches 2C10 1FA7 0F42 F930 52F8  2FC7 5538 7365 B794 9796
gpg --fingerprint 2C101FA70F42F93052F82FC755387365B7949796

# Verify all signed releases
bash scripts/verify-clearsign.sh

# Check derived artifacts are up to date
python3 scripts/release.py --check
```

---

## Common failure modes to avoid

1. **Manual edits to generated files** — `docs/letter.md`, `docs/index.html` markers, `letter/RELEASES.json` drift from what scripts would produce.
2. **Fingerprint formatting** — adding spaces or lowercase to `keys/FINGERPRINT` breaks manifest generation and verification scripts.
3. **Missing `.ots` pairs** — every `.asc` must have a corresponding `.asc.ots` before publishing a GitHub Release.
4. **Breaking the auto-commit guard** — `release.yml` skips pushes whose head commit contains `[release-auto]`. Keep the bot's commit message and that `if:` in sync.
5. **Splitting the release commit** — per-step workflows that each commit (the pre-2026-09-25 design) mean several Pages deploys and queued runs per release. Keep one committing job.
6. **Modifying signed releases** — any change to a `.asc` file invalidates the OpenPGP signature.
7. **CRLF drift on Windows** — see *Line endings* above. Symptom: `release.py --check`
   reports `letter/RELEASES.json is out of date` on a clean checkout, and the
   regenerated manifest changes every `size`/`sha256`. Do not commit that; fix the
   line endings instead.
8. **Editing `scripts/asi-public.asc` by hand** — it is generated from
   `keys/alice-asi-publickey.asc`. CI imports the key from `keys/`
   first, so a stale copy misleads only `verify-clearsign.sh` run on its own.
9. **Letting the signing key expire** — `release.yml` runs `verify-clearsign.sh` before
   it stamps or commits anything (Alice's choice, 2026-09-25). Once the key expires,
   nothing publishes, not even docs edits or proof upgrades, until the renewed public
   key is pushed to `keys/`. Plain `gpg --verify` would return 0 for an expired key,
   printing only `[expired]`, but `verify-clearsign.sh` rejects it. Signing *new*
   releases also fails outright (`Unusable secret key`). Renew ahead of the expiry
   date; `verify-releases` warns 30 days before.
10. **Multi-line `file_pattern` in `git-auto-commit-action`** — it parses the input with `read -r -a ... <<< "$INPUT_FILE_PATTERN"`, which stops at the first newline, so a YAML block scalar silently stages only the first path and drops the rest. Always pass the paths space-separated on one line.
