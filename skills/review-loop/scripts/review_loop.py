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
