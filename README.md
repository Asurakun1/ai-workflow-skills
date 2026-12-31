# ai-workflow-skills

Personal, project-agnostic AI workflow skills, prompting playbook, and starter templates for production-grade multi-agent delivery.

## What's Inside

```text
ai-workflow-skills/
├── .github/workflows/ci.yml              # Cross-platform CI (Ubuntu + Windows)
├── install.ps1                           # Windows global installer (copy-with-sync or -Symlink)
├── install.sh                            # macOS / Linux / Git Bash global installer
├── pyproject.toml                        # pytest + Ruff config
├── skills/
│   └── review-loop/
│       ├── SKILL.md                      # Pre-flight, run_workflow call, non-Antigravity fallback
│       └── scripts/
│           └── review_loop.py            # Bounded deterministic gate + orthogonal review loop
├── templates/
│   └── AGENTS-verification-contract.md   # Drop-in Verification Contract starters by stack
├── docs/
│   ├── production-ai-prompting-workflow.pdf
│   └── review-loop-skill-guide.md
└── tests/
    ├── test_review_loop_unit.py          # Layer 1 (state-machine mocks) + Layer 2 (contract/parity)
    └── smoke/
        └── create_smoke_repos.py         # Layer 3 (3 throwaway mini-repos for live cross-stack proof)
```

## Quick Install

### Global (all repos on this machine — Antigravity)

Defaults to **copy-with-sync** into `~/.gemini/config/skills/<name>/` (avoids Windows symlink elevation errors). Re-run after `git pull` to update.

**Windows (PowerShell):**

```powershell
./install.ps1              # Copy all skills (default)
./install.ps1 -Symlink     # Directory junction (auto-updates on git pull)
./install.ps1 -DryRun      # Preview without writing
```

**macOS / Linux / Git Bash:**

```bash
./install.sh               # Copy all skills (default)
./install.sh --symlink     # Symlink (auto-updates on git pull)
./install.sh --dry-run     # Preview without writing
```

### Per-repo (team-shared in `.agents/skills/`)

```bash
npx skills add https://github.com/nga-SFHA/ai-workflow-skills --skill review-loop
```

## Usage Examples

```text
# Minimal — Standards review only (Spec axis auto-skipped if no issue ref in commits)
/review-loop since main

# Standard — Spec + Standards against an issue or spec file (default 2 rounds, 3M token cap)
/review-loop since main against #42

# High-risk PR — adds Security axis and saves docs/reviews/YYYY-MM-DD-<slug>.md
/review-loop since main against docs/specs/auth.md --security --save-report

# Large branch audit — override token cap explicitly (prefer a narrower base ref for daily use)
/review-loop since v0.1.0 --security --max-tokens 8000000
```

See [`docs/production-ai-prompting-workflow.pdf`](./docs/production-ai-prompting-workflow.pdf) for the full 4-stage prompting workflow and [`docs/review-loop-skill-guide.md`](./docs/review-loop-skill-guide.md) for architecture and recreation details.

## Verification (3 Layers)

```bash
# Layer 1 + 2: Deterministic state-machine tests, frontmatter, compile, guide parity, and Ruff
pytest tests/test_review_loop_unit.py -v
ruff check skills tests

# Installer dry-run
./install.sh --dry-run     # or: ./install.ps1 -DryRun

# Layer 3: Generate 3 throwaway mini-repos for live cross-stack /review-loop smoke tests
python tests/smoke/create_smoke_repos.py --out ./tmp-smoke
```

## Adding Future Skills

Drop a new folder under `skills/<skill-name>/` with a `SKILL.md` (and optional `scripts/`). Both installers and `npx skills add` pick it up automatically.
