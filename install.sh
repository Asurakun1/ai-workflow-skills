#!/usr/bin/env bash
set -euo pipefail

SYMLINK=false
DRY_RUN=false
TARGET="${HOME}/.gemini/config/skills"
SKILL=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --symlink)
      SYMLINK=true
      shift
      ;;
    --target)
      TARGET="${2:?--target requires a path}"
      shift 2
      ;;
    --skill)
      SKILL="${2:?--skill requires a name}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      echo "Usage: ./install.sh [--symlink] [--target <path>] [--skill <name>] [--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_ROOT="${REPO_ROOT}/skills"

if [[ ! -d "${SKILLS_ROOT}" ]]; then
  echo "Skills directory not found: ${SKILLS_ROOT}" >&2
  exit 1
fi

if [[ "${DRY_RUN}" == false ]]; then
  mkdir -p "${TARGET}"
fi

FOUND=false
for dir in "${SKILLS_ROOT}"/*/; do
  [[ -d "${dir}" ]] || continue
  dir="${dir%/}"
  name="$(basename "${dir}")"
  if [[ -n "${SKILL}" && "${name}" != "${SKILL}" ]]; then
    continue
  fi
  FOUND=true
  dest="${TARGET}/${name}"

  if [[ "${SYMLINK}" == true ]]; then
    if [[ "${DRY_RUN}" == true ]]; then
      echo "[DRY-RUN] Would symlink '${dest}' -> '${dir}'"
    else
      rm -rf "${dest}"
      ln -s "${dir}" "${dest}"
      echo "Linked '${name}' -> '${dest}' (symlink)"
    fi
  else
    if [[ "${DRY_RUN}" == true ]]; then
      echo "[DRY-RUN] Would sync-copy '${dir}' -> '${dest}'"
    else
      rm -rf "${dest}"
      cp -R "${dir}" "${dest}"
      echo "Installed '${name}' -> '${dest}' (copy)"
    fi
  fi
done

if [[ "${FOUND}" == false ]]; then
  echo "Skill '${SKILL}' not found under ${SKILLS_ROOT}" >&2
  exit 1
fi

if [[ "${DRY_RUN}" == true ]]; then
  echo "Dry run complete. No files were modified."
else
  echo "Done. Start a new Antigravity chat to use installed skills."
fi
