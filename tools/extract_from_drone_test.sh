#!/usr/bin/env bash
# Rebuild this repository's imported history from the drone_test repository, where the board was designed.
#
# WARNING: force-updates the `drone-test-import` branch, and with --rebase rewrites `main` onto it.
#
#   tools/extract_from_drone_test.sh [--source PATH] [--branch NAME] [--merge | --rebase]
#
# 1. Clones --source (default: ../drone_test beside this repository) at --branch (default: lights-power-board)
#    into a temporary directory. A fresh clone, so the source's working trees are never touched.
# 2. Keeps only the paths in tools/extract/paths.txt, moved into this repository's layout, with their full
#    history, and applies tools/extract/replacements.txt to every file and commit message (git filter-repo).
# 3. Points `drone-test-import` at the result. filter-repo is deterministic, so commits already imported keep
#    their hashes and a re-run only adds the source's new commits on top.
# 4. On the first run, starts `main` there. On later runs, --merge merges the new import into main (use this once
#    main is pushed: nothing is rewritten), and --rebase replays the commits made here onto it (local-only history).
#
# Needs git-filter-repo: on PATH, or run through uvx (no install needed).

set -euo pipefail

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo_root=$(cd "${script_dir}/.." && pwd)
import_branch=drone-test-import
source_repo="${DRONE_TEST_REPO:-${repo_root}/../drone_test}"
source_branch="${DRONE_TEST_BRANCH:-lights-power-board}"
mode=none

while [ $# -gt 0 ]; do
  case "$1" in
    --source) source_repo="$2"; shift 2 ;;
    --branch) source_branch="$2"; shift 2 ;;
    --merge) mode=merge; shift ;;
    --rebase) mode=rebase; shift ;;
    -h|--help) sed -n '2,18p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if git filter-repo --version >/dev/null 2>&1; then
  filter_repo=(git filter-repo)
else
  filter_repo=(uvx git-filter-repo)
fi

work_dir=$(mktemp -d)
cleanup() {
  rm -rf "${work_dir}"
}
trap cleanup EXIT

clone="${work_dir}/drone_test"
echo "Cloning ${source_repo} (${source_branch})"
git clone --quiet --no-local --single-branch --branch "${source_branch}" "${source_repo}" "${clone}"
source_commit=$(git -C "${clone}" rev-parse HEAD)

# Lights code the path list doesn't cover yet: new modules or tests that probably belong here.
kept_sources=$(grep -v -e "^#" -e "==>" "${script_dir}/extract/paths.txt")
uncovered=$(git -C "${clone}" ls-files src tests \
  | grep -E 'light|board_lock|cube_state' \
  | grep -vxF "${kept_sources}" || true)
if [ -n "${uncovered}" ]; then
  echo "WARNING: lights-related files in ${source_branch} that tools/extract/paths.txt does not keep:" >&2
  echo "${uncovered}" | sed 's/^/  /' >&2
fi

grep -v '^#' "${script_dir}/extract/replacements.txt" > "${work_dir}/replacements.txt"
(
  cd "${clone}"
  "${filter_repo[@]}" --force --quiet \
    --paths-from-file "${script_dir}/extract/paths.txt" \
    --replace-text "${work_dir}/replacements.txt" \
    --replace-message "${work_dir}/replacements.txt"
)

cd "${repo_root}"
previous_import=$(git rev-parse --verify --quiet "refs/heads/${import_branch}" || true)
git fetch --quiet "${clone}" "+HEAD:refs/heads/${import_branch}"
new_import=$(git rev-parse "refs/heads/${import_branch}")
echo "${import_branch}: ${new_import} (drone_test ${source_branch} at ${source_commit})"

if ! git rev-parse --verify --quiet HEAD >/dev/null; then
  git reset --quiet --hard "${import_branch}"
  echo "Started main at the import."
elif [ -n "${previous_import}" ] && ! git merge-base --is-ancestor "${previous_import}" "${new_import}"; then
  echo "WARNING: the new import does not contain the previous one (${previous_import}): the source branch was" >&2
  echo "rewritten, or tools/extract/ changed. Rebase main by hand:" >&2
  echo "  git rebase --onto ${import_branch} ${previous_import} main" >&2
  exit 1
elif [ "${previous_import}" = "${new_import}" ]; then
  echo "Nothing new in ${source_branch}."
elif [ "${mode}" != none ] && [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Working tree has changes; commit or stash them, then re-run with --${mode}." >&2
  exit 1
elif [ "${mode}" = merge ]; then
  git checkout --quiet main
  git merge --no-edit -m "Merge the latest drone_test ${source_branch} into main" "${import_branch}"
  echo "Merged the new import into main."
elif [ "${mode}" = rebase ]; then
  git rebase --onto "${import_branch}" "${previous_import}" main
  echo "Rebased main onto the new import."
else
  echo "main still sits on the previous import. Merge it (main is published) or rebase (local only):"
  echo "  git merge ${import_branch}"
  echo "  git rebase --onto ${import_branch} ${previous_import:-<previous import>} main"
fi
