# Reusable `AGENTS.md` Verification Contract Templates

Copy the matching block into a new repository's `AGENTS.md` so every AI agent runs the right gates and reports exact results automatically.

---

## Generic Starter (Any Stack)

```markdown
## Verification contract

Before reporting any code change done, run every gate matching the touched surface and report exact commands with pass/fail counts (or state why a gate was skipped or blocked):

- **Core code / dependencies:** `<typecheck>`, `<lint>`, and `<unit-tests>`.
- **UI, auth, or routes:** `<build>`, then `<e2e / accessibility tests>` against a running server.
- **Database / migrations:** apply schema cleanly on a fresh `<db-engine>` instance and verify constraints.
- **Containers (when requested or Dockerfile/deps change):** rebuild and report image ID + `Created` timestamp (`docker inspect --format '{{.Id}} {{.Created}}' <image>`).
- **New behavior or bug fixes:** add or update tests covering the changed seam alongside the implementation.
```

---

## TypeScript / Next.js + Python Tests

```markdown
## Verification contract

Before reporting any code change done, run every gate matching the touched surface and report exact commands with pass/fail counts (or state why a gate was skipped or blocked):

- **TypeScript / dependencies (`src/`, `package.json`, config):** `npm run typecheck`, `npm run lint`, and `npm test`.
- **Python / test changes (`tests/`, `pyproject.toml`):** `ruff check tests` and `pyright`.
- **UI, layout, auth, or route changes:** `npm run build`, then E2E/accessibility suites against a running server.
- **Schema / Docker changes:** verify migrations against a clean DB instance; when rebuilding images, report `docker inspect --format '{{.Id}} {{.Created}}' <image>`.
- **New behavior or bug fixes:** add or update tests covering the changed seam alongside the implementation.
```

---

## Python Service

```markdown
## Verification contract

Before reporting any code change done, run every gate matching the touched surface and report exact commands with pass/fail counts (or state why a gate was skipped or blocked):

- **Python / dependencies (`src/`, `tests/`, `pyproject.toml`):** `ruff check .`, `pyright` (or `mypy`), and `pytest -v`.
- **Schema / migrations:** apply migrations cleanly on a fresh database instance and run integration tests.
- **Containers (when requested or Dockerfile/deps change):** rebuild and report image ID + `Created` timestamp.
- **New behavior or bug fixes:** add or update tests covering the changed seam alongside the implementation.
```

---

## Go Service

```markdown
## Verification contract

Before reporting any code change done, run every gate matching the touched surface and report exact commands with pass/fail counts (or state why a gate was skipped or blocked):

- **Go / dependencies (`*.go`, `go.mod`, `go.sum`):** `go vet ./...` and `go test -race ./...` (plus `golangci-lint run` if configured).
- **Build check:** `go build ./...`.
- **Containers (when requested or Dockerfile/deps change):** rebuild and report image ID + `Created` timestamp.
- **New behavior or bug fixes:** add or update tests covering the changed seam alongside the implementation.
```
