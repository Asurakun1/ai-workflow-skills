# Custom `/review-loop` Skill — Architecture & Recreation Guide

This document explains how to build, install, verify, and recreate the custom `/review-loop` skill from scratch in any Antigravity environment. It is self-contained: following the steps below produces a working, production-hardened skill with zero external dependencies beyond Antigravity's built-in `run_workflow` tool.

> **Companion document:** See [production-ai-prompting-workflow.pdf](./production-ai-prompting-workflow.pdf) for the broader 4-stage prompting workflow this skill implements the back half of.

---

## 1. Overview & Design Rationale

### What `/review-loop` Does (and Does Not Do)

- **Covers the missing back half:** `/grill-me`, `/plan`, and `/to-spec` already cover aligning intent and planning. `/review-loop` takes over *after* code is written:
  1. Verifies deterministic gates (typecheck, lint, tests, build) exit `0` first.
  2. Spawns fresh, parallel, read-only reviewers along orthogonal axes (**Spec**, **Standards**, and conditional **Security**).
  3. Separates findings via strict JSON schema into `blocking` (defects) vs. `advisory` (code smells / nits).
  4. Fixes **only `blocking`** items in a single fresh fixer pass, then re-runs the deterministic gate and re-reviews.
  5. Terminates deterministically at `blocking == 0` (`PASSED`) or after a hard round cap (`ESCALATE_TO_HUMAN`), never looping indefinitely.
- **Why control flow lives in Python (`run_workflow`), not prose:** Asking an LLM in chat to "count rounds, respect budgets, and keep looping until fixed" fails silently as context grows. Putting the loop, schemas, round cap, and `with_budget(...)` limits in `scripts/review_loop.py` makes termination and cost ceilings deterministic.
- **Why it is user-invoked (`disable-model-invocation: true`):** Setting `disable-model-invocation: true` removes the skill description from the model's always-loaded system prompt, keeping permanent context load at **zero**. You invoke it explicitly with `/review-loop`.
- **Progressive disclosure:** Following Antigravity's official `skills/<name>/scripts/` layout, `SKILL.md` stays short (pre-flight, invocation, final reporting), while loop mechanics, JSON schemas, and prompt briefs live in `scripts/review_loop.py`.

---

## 2. Install Locations & Discovery Precedence

Pick **one** location depending on whether you want the skill across all projects or committed to a single repository:

| Scope | Path | When to Use |
| :--- | :--- | :--- |
| **Global (all repos on this machine)** | `~/.gemini/config/skills/review-loop/`<br>*(Windows: `C:\Users\<username>\.gemini\config\skills\review-loop\`)* | Personal default across every project you open in Antigravity. |
| **Workspace-local (team-shared)** | `<repo>/.agents/skills/review-loop/` | Checked into Git so every teammate gets the exact same skill. |

**Precedence rule:** When both exist with the same `name`, **workspace-local overrides global**.

---

## 3. Exact Directory Structure

```text
review-loop/
├── SKILL.md                 # Required: frontmatter + pre-flight + run_workflow call + report format
└── scripts/
    └── review_loop.py       # Deterministic orchestrator executed via run_workflow
```

---

## 4. Step-by-Step Recreation Guide

### Step 1: Create the Skill Folder

**PowerShell (Windows):**

```powershell
# Option A — Global (all projects)
New-Item -ItemType Directory -Force "$HOME\.gemini\config\skills\review-loop\scripts" | Out-Null

# Option B — Workspace-local (current repo only)
New-Item -ItemType Directory -Force ".agents\skills\review-loop\scripts" | Out-Null
```

**Bash (macOS / Linux / Git Bash):**

```bash
# Option A — Global (all projects)
mkdir -p "$HOME/.gemini/config/skills/review-loop/scripts"

# Option B — Workspace-local (current repo only)
mkdir -p ".agents/skills/review-loop/scripts"
```

---

### Step 2: Create `SKILL.md`

Save the block below verbatim to `<install-root>/review-loop/SKILL.md`.

````markdown
---
name: review-loop
description: "Run a deterministic verification gate and a bounded, budget-capped multi-axis code-review and fix loop over changes since a fixed git ref."
argument-hint: "since <git-ref> [against <spec-path-or-issue#>] [--security] [--rounds 1-3] [--max-tokens <N>] [--save-report]"
disable-model-invocation: true
---

Run a bounded, code-orchestrated verification and orthogonal code-review loop against the current working tree changes relative to a fixed git point.

## Pre-flight (complete before running the workflow)

1. **Pin `fixed_point`:** Use the ref supplied after `since` (branch, tag, or commit SHA). If omitted, ask the user for it before proceeding. Confirm it resolves (`git rev-parse --verify <fixed_point>`) and that changes exist (`git diff --merge-base <fixed_point>` or `git ls-files --others --exclude-standard` is non-empty).
2. **Identify `spec_path`:**
   - If the user provided a path or issue reference (e.g., `against docs/specs/auth.md` or `against #42`), use it verbatim. For issue references, fetch or confirm via `gh issue view` or the repo's configured issue tracker only if the reviewer needs offline content; otherwise pass the issue number/path as a pointer.
   - If none was provided, check commit messages (`git log <fixed_point>..HEAD --oneline`) for issue references.
   - If still none exists, pass `""` (the workflow skips the **Spec** axis and notes `"no spec available"`).
3. **Discover `verify_cmd`:** Read `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `package.json`, `pyproject.toml`, `Makefile`, `go.mod`, `Cargo.toml`, `*.csproj`, or CI workflows to build a single shell command chain matching the touched surfaces (e.g., `npm run typecheck && npm run lint && npm test`, `ruff check . && pytest`, `go test ./...`, `cargo test`). If no automated checks exist, pass `""` and warn the user.
4. **Set `include_security`:** `true` if the user passed `--security` **or** the diff touches auth, sessions, cookies, uploads, SQL/migrations, crypto, permissions, or API route handlers; otherwise `false`.
5. **Set `max_rounds`:** Default `2` (clamped by the script to `1..3`).
6. **Set `max_tokens` & check diff size:** Default `3000000` (accounts for `cache_read_tokens` across multi-turn reviewers). If `--max-tokens <N>` is passed, use it. If `git diff --merge-base <fixed_point> --stat` exceeds ~50 files and `--max-tokens` was not passed, warn the user about the large diff scope (suggesting a narrower ref or a higher `--max-tokens` such as `8000000`).

## Execute the Loop

Resolve the absolute path of the sibling script `./scripts/review_loop.py` relative to this `SKILL.md` file, then call `run_workflow`:

```json
{
  "ScriptPath": "<absolute-path-to>/review-loop/scripts/review_loop.py",
  "Description": "Bounded code-review loop since <fixed_point>",
  "Args": {
    "fixed_point": "<resolved-ref>",
    "spec_path": "<spec-path-or-issue-or-empty>",
    "verify_cmd": "<command-chain-or-empty>",
    "include_security": false,
    "max_rounds": 2,
    "max_tokens": 3000000,
    "max_agents": 12,
    "max_seconds": 900
  }
}
```

## Final Report

Present the script's result plainly—do not merge or rerank axes, and do not auto-fix `advisory` items:

- **`PASSED`:** Report rounds taken, deterministic gate status, total tokens spent, and list any `advisory` items grouped by axis for human triage.
- **`GATE_FAILED`:** Report the exact failing command and raw stderr tail; state that LLM review was skipped because deterministic verification must pass first.
- **`ESCALATE_TO_HUMAN`:** Stop immediately. List every unresolved `blocking` finding with file, line, citation, and required fix, plus any `advisory` items, so the human can decide next steps.
- **`BUDGET_EXCEEDED`:** Report `reason`, `last_phase`, `tokens`, and any `partial_blocking` / `partial_advisory` findings captured in the output so completed work is preserved (note that any reviewer whose completion itself triggered the budget limit can be inspected via its linked workflow step).

If the user passed `--save-report`, write the structured result (using priority tags and `- [ ]` verification checkboxes for any unresolved items) to `docs/reviews/YYYY-MM-DD-<slug>.md` and link it in the reply.

## Fallback (Non-Antigravity Runtimes)

If `run_workflow` is unavailable (e.g., Claude Code, Codex, Cursor), execute the exact same bounded contract manually via isolated subagents:

1. **Deterministic gate first:** Run `verify_cmd`. If it fails, make one minimal fix attempt from raw stderr and re-run; if still red, return `GATE_FAILED` and stop (skip LLM review).
2. **Parallel fresh read-only reviewers:** Spawn independent subagents for **Standards** (plus **Spec** if `spec_path` is set, and **Security** if `include_security` is `true`). Require strict separation of `blocking` (defects / hard rule breaches with citations) vs. `advisory` (code smells / nits).
3. **Bounded fix loop (`max_rounds = 2`, hard ceiling `3`):** If `blocking` is empty, return `PASSED` and list `advisory` items. If `round == max_rounds`, return `ESCALATE_TO_HUMAN` without editing. Otherwise run one fresh fixer scoped strictly to `blocking` items and loop back to step 1.
````

#### Frontmatter Field Reference

| Field | Purpose |
| :--- | :--- |
| `name` | Lowercase hyphenated identifier (`review-loop`); becomes the `/review-loop` slash command. |
| `description` | Human-facing one-line summary (since `disable-model-invocation: true` keeps it out of the model's always-loaded context). |
| `argument-hint` | Optional usage signature shown as a hint when invoking the skill. |
| `disable-model-invocation: true` | **Key optimization:** Ensures zero permanent context load in unrelated chats. Remove this line only if you want other skills or the model to trigger `/review-loop` autonomously. |

---

### Step 3: Create `scripts/review_loop.py`

Save the script below verbatim to `<install-root>/review-loop/scripts/review_loop.py`.

> **Runtime note:** This script uses Antigravity's `run_workflow` built-in primitives (`args`, `phase`, `log`, `agent`, `parallel`, `with_budget`, `tokens_used`, `BudgetExceeded`). Top-level `await` is natively supported inside `run_workflow`—do **not** wrap it in `asyncio.run(...)`.

```python
import json
import re

# ---------------------------------------------------------------------------
# Configuration (passed via run_workflow Args)
# ---------------------------------------------------------------------------
_FIXED_POINT_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._/@~^+-]*\Z")


def validate_fixed_point(value) -> str:
    if not isinstance(value, str) or "\n" in value or "\r" in value:
        raise ValueError(
            f"Invalid fixed_point {value!r}: must be a single-line safe git ref string."
        )
    ref = value.strip()
    if (
        not ref
        or not _FIXED_POINT_RE.fullmatch(ref)
        or ".." in ref
        or "//" in ref
        or ref.endswith("/")
        or ref.endswith(".lock")
    ):
        raise ValueError(
            f"Invalid fixed_point {value!r}: must start with an alphanumeric character, "
            "contain only [A-Za-z0-9._/@~^+-], and omit '..', '//', trailing '/', or '.lock'."
        )
    return ref


FIXED_POINT = validate_fixed_point(args["fixed_point"])
SPEC_PATH = str(args.get("spec_path") or "").strip()
VERIFY_CMD = str(args.get("verify_cmd") or "").strip()
INCLUDE_SECURITY = bool(args.get("include_security", False))

# Hard clamp: default 2, never allow fewer than 1 or more than 3 rounds.
MAX_ROUNDS = max(1, min(3, int(args.get("max_rounds", 2))))

# Note: tokens_used()["total_tokens"] includes cache_read_tokens, which often
# dominate multi-turn tool-using runs (e.g., ~90% of total tokens). Default
# 3_000_000 fits typical 5-15 file feature slices across 2 rounds; pass a
# higher value for large multi-commit diffs.
MAX_TOKENS = int(args.get("max_tokens", 3_000_000))
MAX_AGENTS = int(args.get("max_agents", 12))
MAX_SECONDS = int(args.get("max_seconds", 900))

# ---------------------------------------------------------------------------
# Strict JSON Output Contracts
# ---------------------------------------------------------------------------
GATE_SCHEMA = {
    "type": "object",
    "properties": {
        "passed": {"type": "boolean"},
        "exit_code": {"type": "integer"},
        "command": {"type": "string"},
        "stderr_tail": {"type": "string"},
    },
    "required": ["passed", "exit_code", "command", "stderr_tail"],
}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "axis": {"type": "string"},
        "blocking": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "lines": {"type": "string"},
                    "citation": {"type": "string"},
                    "issue": {"type": "string"},
                    "required_fix": {"type": "string"},
                },
                "required": ["file", "lines", "citation", "issue", "required_fix"],
            },
        },
        "advisory": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["axis", "blocking", "advisory"],
}

# Fowler code smells baseline (applied only as advisory judgement calls unless
# overridden by documented repo standards).
SMELL_BASELINE = (
    "Mysterious Name, Duplicated Code, Feature Envy, Data Clumps, "
    "Primitive Obsession, Repeated Switches, Shotgun Surgery, Divergent Change, "
    "Speculative Generality, Message Chains, Middle Man, Refused Bequest"
)

# Shared progress state so BudgetExceeded still surfaces completed findings.
progress = {
    "last_phase": None,
    "rounds_completed": 0,
    "partial_blocking": [],
    "partial_advisory": [],
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def gate_ok(gate: dict) -> bool:
    return (
        isinstance(gate, dict)
        and gate.get("passed") is True
        and type(gate.get("exit_code")) is int
        and gate.get("exit_code") == 0
    )


async def run_gate(round_num: int, label: str):
    if not VERIFY_CMD:
        log(f"Round {round_num} ({label}): verify_cmd is empty; skipping deterministic gate.")
        return {
            "passed": True,
            "exit_code": 0,
            "command": "(skipped: no verify_cmd provided)",
            "stderr_tail": "",
        }
    return await agent(
        (
            f"Run this exact verification command chain in the workspace:\n"
            f"`{VERIFY_CMD}`\n\n"
            f"Return `passed=true` strictly when the exit code is 0. "
            f"If it fails, include the raw stderr/stdout tail (last ~120 lines) "
            f"verbatim in `stderr_tail` without summarizing away errors."
        ),
        schema=GATE_SCHEMA,
        role=f"Gate R{round_num} ({label})",
        model="flash",
    )


def build_review_axes():
    diff_ref = (
        f"Inspect changes via `git diff --merge-base {FIXED_POINT} --stat`, then "
        f"`git diff --merge-base {FIXED_POINT} -- <path>` for relevant files, plus "
        f"untracked files from `git ls-files --others --exclude-standard` and commits "
        f"from `git log {FIXED_POINT}..HEAD --oneline`.\n"
        f"Working-tree rule: ALWAYS evaluate the current working tree state on disk "
        f"(NOT historical committed snapshots in `{FIXED_POINT}..HEAD` that have "
        f"already been fixed in the working tree, unless an axis-specific exception "
        f"below applies). Never classify an issue as `blocking` solely because a "
        f"working-tree fix has not been committed yet (note uncommitted fixes as "
        f"`advisory` at most). If `git diff --merge-base {FIXED_POINT}` is empty and "
        f"there are no untracked files, check the current on-disk contents of files "
        f"touched in `{FIXED_POINT}..HEAD` and report zero `blocking` findings when "
        f"the working tree satisfies this axis (subject to any axis-specific "
        f"exception below).\n"
        f"Efficiency & scope: focus strictly on changed hunks and read surrounding "
        f"lines only as needed; do not read entire large unchanged files."
    )
    axes = []

    if SPEC_PATH:
        axes.append(
            (
                "Spec",
                (
                    f"Axis: Spec Compliance.\n{diff_ref}\n"
                    f"Spec pointer: `{SPEC_PATH}` (read it directly; if it is an issue "
                    f"reference like `#42`, read it with `gh issue view` or the repo's "
                    f"configured tracker CLI).\n\n"
                    f"Classify as `blocking`:\n"
                    f"- Requirements asked for in the spec that are missing or partial.\n"
                    f"- Behavior that contradicts the spec.\n"
                    f"- Unrequested behavior / scope creep.\n"
                    f"Quote the exact spec line in `citation` for every blocking item. "
                    f"Put minor clarifications in `advisory`. Keep findings concise and grounded."
                ),
            )
        )

    axes.append(
        (
            "Standards",
            (
                f"Axis: Repo Standards & Design Smells.\n{diff_ref}\n"
                f"Standards sources: read `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, "
                f"`CONTRIBUTING.md`, `CODING_STANDARDS.md`, and `GLOSSARY.md` if they exist. "
                f"List filenames in `docs/adr/` and `docs/architecture/` first and read ONLY "
                f"the docs relevant to the touched files/domains (never read every ADR/doc in "
                f"the directory).\n\n"
                f"Rules:\n"
                f"- Skip anything enforced automatically by compilers, linters, or formatters.\n"
                f"- Classify ONLY hard breaches of documented repo rules/ADRs as `blocking`, "
                f"citing the exact file and rule in `citation`.\n"
                f"- Baseline Fowler smells ({SMELL_BASELINE}) are ALWAYS `advisory` "
                f"judgement calls, and documented repo standards override the baseline.\n"
                f"Do not modify any files."
            ),
        )
    )

    if INCLUDE_SECURITY:
        axes.append(
            (
                "Security",
                (
                    f"Axis: Security & Data Integrity.\n{diff_ref}\n"
                    f"Prioritize changed auth, session, proxy, API route, upload, and "
                    f"SQL/schema hunks. Check for fail-open auth/authorization, missing "
                    f"tenant/user scoping (IDOR), injection risks (SQL, XSS, command, "
                    f"template, CSV formula), unsafe file upload handling, hardcoded secrets, "
                    f"missing rate limits on sensitive routes, and leaky error responses.\n"
                    f"Classify exploitable defects or broken security invariants as `blocking` "
                    f"(cite the violated invariant or OWASP/repo rule). Put defense-in-depth "
                    f"suggestions in `advisory`.\n"
                    f"Committed-secrets exception (overrides the working-tree rule above): "
                    f"also check commit diffs in `{FIXED_POINT}..HEAD` (e.g., via "
                    f"`git log -p --no-merges {FIXED_POINT}..HEAD`) for real secrets, "
                    f"credentials, API tokens, or private keys (ignore obvious test "
                    f"fixtures or dummy placeholders). Removing a leaked secret from the "
                    f"working tree does NOT remediate its exposure in git history; "
                    f"classify any real secret committed in `{FIXED_POINT}..HEAD` as "
                    f"`blocking` even if already removed on disk, citing secret exposure "
                    f"in git history and requiring credential rotation/revocation and "
                    f"history scrubbing.\n"
                    f"Call `finish` promptly once concrete findings are verified. "
                    f"Do not modify any files."
                ),
            )
        )

    return axes


def normalize_review(rev: dict, round_num: int):
    axis_name = rev["axis"]
    blocking = [
        {
            "round": round_num,
            "axis": axis_name,
            "file": b["file"],
            "lines": b["lines"],
            "citation": b["citation"],
            "issue": b["issue"],
            "required_fix": b["required_fix"],
        }
        for b in rev["blocking"]
    ]
    advisory = [f"[R{round_num} {axis_name}] {note}" for note in rev["advisory"]]
    return blocking, advisory


async def run_reviewer(item, round_num: int):
    axis_label, prompt = item
    rev = await agent(
        prompt,
        schema=REVIEW_SCHEMA,
        role=f"{axis_label} Reviewer R{round_num}",
    )
    blocking, advisory = normalize_review(rev, round_num)
    progress["partial_blocking"].extend(blocking)
    progress["partial_advisory"].extend(advisory)
    log(
        f"Round {round_num} {axis_label}: {len(blocking)} blocking, "
        f"{len(advisory)} advisory."
    )
    return {"blocking": blocking, "advisory": advisory}


# ---------------------------------------------------------------------------
# Main Bounded Review Loop
# ---------------------------------------------------------------------------
async def run_loop(scope):
    advisory_all = []
    skipped_axes = [] if SPEC_PATH else ["Spec (no spec available)"]

    for round_num in range(1, MAX_ROUNDS + 1):
        # Clear prior round's blocking findings (partial_advisory stays cumulative)
        progress["partial_blocking"] = []

        # 1. Deterministic gate BEFORE any LLM reviewer runs
        progress["last_phase"] = f"Round {round_num}/{MAX_ROUNDS} — Deterministic Gate"
        phase(progress["last_phase"])
        gate = await run_gate(round_num, "Check")
        if not gate_ok(gate):
            log(f"Round {round_num} gate failed (exit {gate['exit_code']}); attempting one fix.")
            await agent(
                (
                    f"Fix the failing verification checks below with minimal, scoped edits. "
                    f"Do not refactor unrelated files.\n"
                    f"Command: `{gate['command']}` (exit {gate['exit_code']})\n"
                    f"<stderr>\n{gate['stderr_tail']}\n</stderr>"
                ),
                schema={"type": "string"},
                role=f"Gate Fixer R{round_num}",
            )
            gate = await run_gate(round_num, "Re-check")
            if not gate_ok(gate):
                return {
                    "status": "GATE_FAILED",
                    "round": round_num,
                    "gate": gate,
                    "skipped_axes": skipped_axes,
                    "advisory": advisory_all,
                    "tokens": tokens_used(scope),
                }

        # 2. Parallel orthogonal read-only reviewers in fresh contexts
        progress["last_phase"] = f"Round {round_num}/{MAX_ROUNDS} — Parallel Orthogonal Review"
        phase(progress["last_phase"])
        axes = build_review_axes()
        reviews = await parallel(
            axes,
            lambda item: run_reviewer(item, round_num),
        )

        # 3. Separate blocking defects from non-blocking advisory notes
        blocking = []
        for rev in reviews:
            blocking.extend(rev["blocking"])
            advisory_all.extend(rev["advisory"])

        progress["rounds_completed"] = round_num
        log(
            f"Round {round_num}: {len(blocking)} blocking finding(s), "
            f"{len(advisory_all)} advisory total."
        )

        # 4. Exit condition: zero blocking defects
        if not blocking:
            return {
                "status": "PASSED",
                "rounds": round_num,
                "fixed_point": FIXED_POINT,
                "spec_path": SPEC_PATH or None,
                "gate_command": gate["command"],
                "skipped_axes": skipped_axes,
                "advisory": advisory_all,
                "tokens": tokens_used(scope),
            }

        # 5. Hard cap reached — halt and escalate instead of leaving unreviewed edits
        if round_num == MAX_ROUNDS:
            return {
                "status": "ESCALATE_TO_HUMAN",
                "rounds": round_num,
                "fixed_point": FIXED_POINT,
                "spec_path": SPEC_PATH or None,
                "skipped_axes": skipped_axes,
                "unresolved_blocking": blocking,
                "advisory": advisory_all,
                "tokens": tokens_used(scope),
            }

        # 6. Single fresh fixer targeting ONLY blocking findings
        progress["last_phase"] = f"Round {round_num}/{MAX_ROUNDS} — Fix Blocking Findings"
        phase(progress["last_phase"])
        blocking_text = "\n".join(
            f"- [{b['axis']}] {b['file']}:{b['lines']} | {b['issue']} "
            f"| Citation: {b['citation']} | Required fix: {b['required_fix']}"
            for b in blocking
        )
        await agent(
            (
                "Apply ONLY the minimal changes required to resolve the blocking findings "
                "below. Do not address advisory notes and do not refactor unrelated code.\n"
                "Never rewrite git history (no `git commit --amend`, `rebase`, `reset`, "
                "or history scrubbing): if a blocking finding involves a secret leaked in "
                "git history, only remove it from working-tree files and leave credential "
                "rotation and history scrubbing for human escalation.\n"
                + (f"Spec pointer: `{SPEC_PATH}`\n" if SPEC_PATH else "")
                + f"\n<blocking_findings>\n{blocking_text}\n</blocking_findings>"
            ),
            schema={"type": "string"},
            role=f"Review Fixer R{round_num}",
        )


try:
    result = await with_budget(
        run_loop,
        max_tokens=MAX_TOKENS,
        max_agents=MAX_AGENTS,
        max_seconds=MAX_SECONDS,
    )
except BudgetExceeded as exc:
    result = {
        "status": "BUDGET_EXCEEDED",
        "reason": str(exc),
        "last_phase": progress["last_phase"],
        "rounds_completed": progress["rounds_completed"],
        "partial_blocking": progress["partial_blocking"],
        "partial_advisory": progress["partial_advisory"],
        "tokens": tokens_used(),
    }

print(json.dumps(result, indent=2))
```

---

## 5. Usage Examples

```text
# Minimal — Standards review only (Spec axis auto-skipped if no issue ref in commits)
/review-loop since main

# Standard — Spec + Standards against a GitHub issue or spec file (default 2 rounds, 3M token cap)
/review-loop since main against #42

# High-risk PR — adds Security axis and writes an audit report to docs/reviews/
/review-loop since main against docs/research/auth.md --security --save-report

# Large branch audit — override token cap explicitly (or prefer a narrower base ref)
/review-loop since v0.1.0-a0.3.0 --security --max-tokens 8000000
```

---

## 6. Verification Checklist After Recreating

1. **Syntax-check `review_loop.py`:** Because the script uses top-level `await`, pass `ast.PyCF_ALLOW_TOP_LEVEL_AWAIT` to Python's `compile(...)` rather than running `python scripts/review_loop.py` directly:

   ```bash
   python -c "import ast, pathlib; src = pathlib.Path('scripts/review_loop.py').read_text(encoding='utf-8'); compile(src, 'review_loop.py', 'exec', flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT); print('Syntax OK')"
   ```

   *(Run from inside your `review-loop/` directory, or replace `'scripts/review_loop.py'` with the full path.)*

2. **Check skill discovery:** Start a new Antigravity chat and type `/review-loop` — confirm it appears in the slash-command picker. If it does not appear:
   - Verify the folder is directly under `skills/review-loop/SKILL.md` (no extra nesting).
   - Verify the YAML frontmatter opens and closes cleanly with `---` and contains both `name` and `description`.
3. **Dry-run on a small branch:** Create a temporary 1-file edit on a feature branch and run `/review-loop since main` to confirm:
   - The gate runs first with `model="flash"`.
   - Reviewers return schema-valid JSON separating `blocking` and `advisory`.
   - A clean diff finishes in 1 round with `"status": "PASSED"`.

---

## 7. Tuning & Cross-Harness Portability

### Adjusting Budgets & Diff Scope

- **Keep diffs scoped to a feature slice:** Point `since` at the feature branch base or recent commit (e.g., `since HEAD~1` or `since <base-branch>`). Reviewing a 200-file branch dump forces reviewers to re-read hundreds of thousands of cached tokens per step.
- **`max_tokens` (`3_000_000` default):** Because `tokens_used()["total_tokens"]` includes `cache_read_tokens` (~90% of total tokens in multi-turn tool-using runs), `3_000_000` comfortably covers typical 5–15 file PRs across 2 rounds. Pass `--max-tokens 8000000` (or higher) only for intentional full-branch audits.
- **Partial results on `BUDGET_EXCEEDED`:** `review_loop.py` tracks `last_phase`, `rounds_completed`, `partial_blocking`, and `partial_advisory` outside `run_loop`, so any completed reviewer findings survive a budget halt.
- **`max_agents` (`12` default):** Rough ceiling for `3` rounds × `(gate + gate_fixer + 3 reviewers + review_fixer)`. Remember `max_rounds` is clamped to `3`.
- **`max_seconds` (`900` default):** 15 minutes; raise if your deterministic gate includes slow browser/E2E suites or Docker builds.

### Porting to Other AI Harnesses or CI

The skill is intentionally decoupled from Antigravity-specific prose. To recreate the same contract in another tool (e.g., Claude Code, Codex, LangGraph, or GitHub Actions):

1. Keep `SKILL.md`'s 6 pre-flight inputs (`fixed_point`, `spec_path`, `verify_cmd`, `include_security`, `max_rounds`, `max_tokens`).
2. Keep `GATE_SCHEMA`, `REVIEW_SCHEMA`, and `SMELL_BASELINE` unchanged.
3. Replace Antigravity's `agent(...)` / `parallel(...)` / `with_budget(...)` calls with the target harness's equivalent subagent runner, concurrent gather (`asyncio.gather` / `Promise.all`), and token/timeout guardrails.
