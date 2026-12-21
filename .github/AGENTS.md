# .github/ — Codex Guide

## Directory purpose
- GitHub Actions workflows and helper scripts that verify releases, regenerate artifacts, stamp/upgrade OpenTimestamps proofs, and coordinate with GitHub Pages deployments.

## Key workflows/commands
- Workflow definitions in `.github/workflows/` drive signature verification, manifest refresh, OTS stamping/upgrades, and README fingerprint sync.
- Helper scripts in `.github/scripts/` support those workflows (listing the generated paths and checking that a release commit leaves none out).

## File map (every tracked item)
| filename | what it does | important invariants / gotchas | how it’s used |
| --- | --- | --- | --- |
| `AGENTS.md` | Directory guide (this file). | Keep aligned with workflow/script contents. | Contributor reference. |
| `scripts/` | Workflow helper utilities (see `.github/scripts/AGENTS.md`). | Need only bash and git, so they also run locally. | Called by `release.yml` when it builds the release commit. |
| `workflows/` | GitHub Actions workflow definitions (see `.github/workflows/AGENTS.md`). | Preserve concurrency groups and auto-commit settings. | Runs CI/release/OTS automation. |

## Codex operating guidance
- Edit policy: Modify workflows/scripts cautiously; keep the single committing job, concurrency groups, and permissions intact to avoid CI races.
- Validation: Use `act` locally if available or rely on GitHub Actions results; sanity-check referenced paths and commands exist.
- Common failure modes: breaking auto-commit permissions, or misaligning workflow triggers with artifact locations.
