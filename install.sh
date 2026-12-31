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

REPO_ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILLS_ROOT="${REPO_ROOT}/skills"

if [[ ! -d "${SKILLS_ROOT}" ]]; then
  echo "Skills directory not found: ${SKILLS_ROOT}" >&2
  exit 1
fi

resolve_real_path() {
  local input="$1"
  local abs cur leaf next part idx
  local -a tail=()
  local -a stack=()
  local -a parts=()

  if [[ "${input}" == /* ]]; then
    abs="${input}"
  else
    abs="${PWD}/${input}"
  fi

  IFS='/' read -r -a parts <<< "${abs}"
  for part in ${parts[@]+"${parts[@]}"}; do
    if [[ -z "${part}" || "${part}" == "." ]]; then
      continue
    elif [[ "${part}" == ".." ]]; then
      if [[ ${#stack[@]} -gt 0 ]]; then
        idx=$(( ${#stack[@]} - 1 ))
        unset "stack[${idx}]"
      fi
    else
      stack+=("${part}")
    fi
  done

  if [[ ${#stack[@]} -eq 0 ]]; then
    abs="/"
  else
    abs=""
    for part in "${stack[@]}"; do
      abs="${abs}/${part}"
    done
  fi

  cur="${abs}"
  while [[ ! -d "${cur}" ]]; do
    if [[ "${cur}" == "/" ]]; then
      break
    fi
    leaf="${cur##*/}"
    tail=("${leaf}" ${tail[@]+"${tail[@]}"})
    next="${cur%/*}"
    cur="${next:-/}"
  done

  if [[ -d "${cur}" ]]; then
    cur="$(cd -P "${cur}" && pwd -P)"
  fi

  if [[ ${#tail[@]} -gt 0 ]]; then
    for part in "${tail[@]}"; do
      if [[ "${cur}" == "/" ]]; then
        cur="/${part}"
      else
        cur="${cur}/${part}"
      fi
      if [[ -d "${cur}" ]]; then
        cur="$(cd -P "${cur}" && pwd -P)"
      fi
    done
  fi

  printf '%s\n' "${cur}"
}

is_same_or_under() {
  local candidate="$1"
  local base="$2"
  [[ "${candidate}" == "${base}" || "${candidate}" == "${base}/"* ]]
}

RESOLVED_SKILLS_ROOT="$(resolve_real_path "${SKILLS_ROOT}")"
RESOLVED_TARGET="$(resolve_real_path "${TARGET}")"
if is_same_or_under "${RESOLVED_TARGET}" "${RESOLVED_SKILLS_ROOT}"; then
  echo "Target directory '${RESOLVED_TARGET}' must not equal or reside under '${RESOLVED_SKILLS_ROOT}'" >&2
  exit 1
fi

if [[ "${DRY_RUN}" == false ]]; then
  mkdir -p "${RESOLVED_TARGET}"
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
  resolved_dir="$(resolve_real_path "${dir}")"
  dest="${RESOLVED_TARGET}/${name}"

  if [[ -e "${dest}" && ! -L "${dest}" ]]; then
    resolved_dest="$(resolve_real_path "${dest}")"
    if is_same_or_under "${resolved_dest}" "${RESOLVED_SKILLS_ROOT}" \
      || is_same_or_under "${RESOLVED_SKILLS_ROOT}" "${resolved_dest}" \
      || is_same_or_under "${resolved_dest}" "${resolved_dir}" \
      || is_same_or_under "${resolved_dir}" "${resolved_dest}"; then
      echo "Destination '${resolved_dest}' overlaps protected skills path" >&2
      exit 1
    fi
  fi

  if [[ "${SYMLINK}" == true ]]; then
    if [[ "${DRY_RUN}" == true ]]; then
      echo "[DRY-RUN] Would symlink '${dest}' -> '${resolved_dir}'"
    else
      rm -rf "${dest}"
      ln -s "${resolved_dir}" "${dest}"
      echo "Linked '${name}' -> '${dest}' (symlink)"
    fi
  else
    if [[ "${DRY_RUN}" == true ]]; then
      echo "[DRY-RUN] Would sync-copy '${resolved_dir}' -> '${dest}'"
    else
      rm -rf "${dest}"
      cp -R "${resolved_dir}" "${dest}"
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
