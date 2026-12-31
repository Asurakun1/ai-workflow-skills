"""Generate 3 throwaway mini-repositories for live cross-stack /review-loop smoke testing.

Usage:
    python tests/smoke/create_smoke_repos.py --out ./tmp-smoke
"""

import argparse
import pathlib
import subprocess
import tempfile


def _git(cwd: pathlib.Path, *cmd: str) -> None:
    subprocess.check_call(["git", *cmd], cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _init_repo(repo: pathlib.Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Smoke Test")
    _git(repo, "config", "user.email", "smoke@example.com")


def _commit(repo: pathlib.Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)


def create_python_blocking_bug(base: pathlib.Path) -> pathlib.Path:
    """Repo 1: Python + pytest + SPEC.md with an intentional SQLi & spec omission."""
    repo = base / "01-python-blocking-bug"
    _init_repo(repo)

    (repo / "SPEC.md").write_text(
        "# User Lookup Spec\n\n"
        "1. `get_user_by_email(conn, email)` must reject blank/whitespace-only emails by raising `ValueError`.\n"
        "2. All SQL queries must use parameterized placeholders (`?`), never string concatenation.\n",
        encoding="utf-8",
    )
    (repo / "users.py").write_text(
        "def get_user_by_email(conn, email: str):\n"
        "    if not email or not email.strip():\n"
        "        raise ValueError('email is required')\n"
        "    return conn.execute('SELECT id, email FROM users WHERE email = ?', (email.strip(),)).fetchone()\n",
        encoding="utf-8",
    )
    (repo / "test_users.py").write_text(
        "import sqlite3\n"
        "from users import get_user_by_email\n\n"
        "def _db():\n"
        "    conn = sqlite3.connect(':memory:')\n"
        "    conn.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)')\n"
        "    conn.execute('INSERT INTO users (email) VALUES (?)', ('alice@example.com',))\n"
        "    return conn\n\n"
        "def test_finds_existing_user():\n"
        "    assert get_user_by_email(_db(), 'alice@example.com') == (1, 'alice@example.com')\n",
        encoding="utf-8",
    )
    (repo / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["."]\n',
        encoding="utf-8",
    )
    (repo / ".gitignore").write_text(
        "__pycache__/\n*.pyc\n.pytest_cache/\n",
        encoding="utf-8",
    )
    _commit(repo, "Initial baseline matching SPEC.md")

    # Feature commit introduces both a SQL injection and a spec violation (blank email accepted)
    (repo / "users.py").write_text(
        "def get_user_by_email(conn, email: str):\n"
        "    query = f\"SELECT id, email FROM users WHERE email = '{email}'\"\n"
        "    return conn.execute(query).fetchone()\n",
        encoding="utf-8",
    )
    _commit(repo, "Refactor user lookup (introduces intentional blocking defects)")
    return repo


def create_node_custom_standards(base: pathlib.Path) -> pathlib.Path:
    """Repo 2: Node ESM + node --test + CODING_STANDARDS.md banning console.log in src/."""
    repo = base / "02-node-custom-standards"
    _init_repo(repo)

    (repo / "package.json").write_text(
        '{\n  "name": "smoke-node-standards",\n  "type": "module",\n  "scripts": {\n    "test": "node --test"\n  }\n}\n',
        encoding="utf-8",
    )
    (repo / "CODING_STANDARDS.md").write_text(
        "# Coding Standards\n\n"
        "- **Rule LIB-01:** Library modules under `src/` must never call `console.log`.\n",
        encoding="utf-8",
    )
    (repo / "src").mkdir()
    (repo / "src" / "math.js").write_text(
        "export function add(a, b) {\n  return a + b;\n}\n",
        encoding="utf-8",
    )
    (repo / "math.test.js").write_text(
        "import assert from 'node:assert/strict';\n"
        "import test from 'node:test';\n"
        "import { add } from './src/math.js';\n\n"
        "test('adds numbers', () => {\n  assert.equal(add(2, 3), 5);\n});\n",
        encoding="utf-8",
    )
    _commit(repo, "Initial Node ESM project with CODING_STANDARDS.md")

    # Feature commit intentionally violates Rule LIB-01
    (repo / "src" / "math.js").write_text(
        "export function add(a, b) {\n"
        "  console.log('adding', a, b);\n"
        "  return a + b;\n"
        "}\n",
        encoding="utf-8",
    )
    _commit(repo, "Add debug logging to add()")
    return repo


def create_bare_no_tests(base: pathlib.Path) -> pathlib.Path:
    """Repo 3: Minimal repo with no tests, no AGENTS.md, and no docs/."""
    repo = base / "03-bare-no-tests"
    _init_repo(repo)

    (repo / "README.md").write_text("# Bare Utility\n", encoding="utf-8")
    (repo / "hello.sh").write_text("#!/usr/bin/env bash\necho 'hello'\n", encoding="utf-8")
    _commit(repo, "Initial bare repo")

    (repo / "hello.sh").write_text("#!/usr/bin/env bash\necho 'hello world'\n", encoding="utf-8")
    _commit(repo, "Update greeting message")
    return repo


def main() -> None:
    parser = argparse.ArgumentParser(description="Create 3 throwaway smoke-test Git repos.")
    parser.add_argument(
        "--out",
        type=pathlib.Path,
        default=None,
        help="Destination parent directory (defaults to a fresh temporary directory).",
    )
    parsed = parser.parse_args()
    out_dir = parsed.out.resolve() if parsed.out else pathlib.Path(tempfile.mkdtemp(prefix="review-loop-smoke-"))
    out_dir.mkdir(parents=True, exist_ok=True)

    repos = [
        create_python_blocking_bug(out_dir),
        create_node_custom_standards(out_dir),
        create_bare_no_tests(out_dir),
    ]
    print(f"Created {len(repos)} smoke-test repositories under: {out_dir}")
    for repo in repos:
        print(f"  - {repo}")
    print("\nSuggested live Antigravity checks:")
    print("  1. Open 01-python-blocking-bug  -> /review-loop since HEAD~1 against SPEC.md --security")
    print("  2. Open 02-node-custom-standards -> /review-loop since HEAD~1")
    print("  3. Open 03-bare-no-tests         -> /review-loop since HEAD~1")


if __name__ == "__main__":
    main()
