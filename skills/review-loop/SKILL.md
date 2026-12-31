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
