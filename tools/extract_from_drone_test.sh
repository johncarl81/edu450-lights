#!/usr/bin/env bash
# Bring this repository up to date with the board's working copy in the drone_test repository.
#
# WARNING: changes files in this working tree and makes a commit on the current branch.
#
#   tools/extract_from_drone_test.sh [--source PATH] [--branch NAME] [--commit SHA] [--summary TEXT]
#
# 1. Clones --source (default: ../drone_test beside this repository) at --branch (default: lights-power-board)
#    into a temporary directory. A fresh clone, so the source's working trees are never touched.
# 2. Keeps only the paths in tools/extract/paths.txt, moved into this repository's layout, and applies
#    tools/extract/replacements.txt to every file (git filter-repo).
# 3. Takes the difference between the last imported upstream commit (tools/extract/IMPORTED) and --commit (default:
#    the branch tip), both as filtered, and applies it here three-way, so changes made in this repository to the
#    same files are kept.
# 4. Records the new upstream commit in tools/extract/IMPORTED and makes ONE commit:
#    "Update board from drone_test <short sha>: <summary>" (default summary: that commit's subject line).
#
# On a conflict it stops with the conflicts marked in the working tree; resolve them, `git add` the files, and commit
# with `git commit -F .git/IMPORT_MSG`. Only the resulting files are copied, none of drone_test's history.
#
# Needs git-filter-repo: on PATH, or run through uvx (no install needed).

set -euo pipefail

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo_root=$(cd "${script_dir}/.." && pwd)
imported_file="${script_dir}/extract/IMPORTED"
source_repo="${DRONE_TEST_REPO:-${repo_root}/../drone_test}"
source_branch="${DRONE_TEST_BRANCH:-lights-power-board}"
target_commit=""
summary=""

while [ $# -gt 0 ]; do
  case "$1" in
    --source) source_repo="$2"; shift 2 ;;
    --branch) source_branch="$2"; shift 2 ;;
    --commit) target_commit="$2"; shift 2 ;;
    --summary) summary="$2"; shift 2 ;;
    -h|--help) sed -n '2,21p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if git filter-repo --version >/dev/null 2>&1; then
  filter_repo=(git filter-repo)
else
  filter_repo=(uvx git-filter-repo)
fi

cd "${repo_root}"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "The working tree has changes; commit or stash them first." >&2
  exit 1
fi
previous=$(tr -d '[:space:]' < "${imported_file}")

work_dir=$(mktemp -d)
cleanup() {
  rm -rf "${work_dir}"
}
trap cleanup EXIT

clone="${work_dir}/drone_test"
echo "Cloning ${source_repo} (${source_branch})"
git clone --quiet --no-local --single-branch --branch "${source_branch}" "${source_repo}" "${clone}"
target=$(git -C "${clone}" rev-parse --verify "${target_commit:-HEAD}^{commit}")
if ! git -C "${clone}" merge-base --is-ancestor "${previous}" "${target}"; then
  echo "${previous} (tools/extract/IMPORTED) is not an ancestor of ${target}; was ${source_branch} rewritten?" >&2
  exit 1
fi
if [ "${previous}" = "${target}" ]; then
  echo "Already at drone_test ${target:0:7}; nothing to do."
  exit 0
fi
short=${target:0:7}
summary="${summary:-$(git -C "${clone}" log -1 --format=%s "${target}")}"
upstream_log=$(git -C "${clone}" log --format='  %h %s' "${previous}..${target}")
# Ancestry before filtering: filter-repo drops commits that touch none of the kept paths, and such a commit's tree is
# its nearest kept ancestor's.
git -C "${clone}" rev-list "${previous}" > "${work_dir}/previous_ancestry"
git -C "${clone}" rev-list "${target}" > "${work_dir}/target_ancestry"

# Lights code the path list doesn't cover yet: new modules or tests that probably belong here.
kept_sources=$(grep -v -e "^#" -e "==>" "${script_dir}/extract/paths.txt")
uncovered=$(git -C "${clone}" ls-tree -r --name-only "${target}" src tests \
  | grep -E 'light|board_lock|cube_state' \
  | grep -vxF "${kept_sources}" || true)
if [ -n "${uncovered}" ]; then
  echo "WARNING: lights-related files at ${short} that tools/extract/paths.txt does not keep:" >&2
  echo "${uncovered}" | sed 's/^/  /' >&2
fi

grep -v '^#' "${script_dir}/extract/replacements.txt" > "${work_dir}/replacements.txt"
(
  cd "${clone}"
  "${filter_repo[@]}" --force --quiet \
    --paths-from-file "${script_dir}/extract/paths.txt" \
    --replace-text "${work_dir}/replacements.txt"
)

commit_map="${clone}/.git/filter-repo/commit-map"
filtered_commit() {
  awk 'NR == FNR { map[$1] = $2; next }
       ($1 in map) && map[$1] !~ /^0+$/ { print map[$1]; exit }' "${commit_map}" "$1"
}
from=$(filtered_commit "${work_dir}/previous_ancestry")
to=$(filtered_commit "${work_dir}/target_ancestry")
if [ -z "${from}" ] || [ -z "${to}" ]; then
  echo "Could not find the filtered commits for ${previous:0:7} and ${short}." >&2
  exit 1
fi

git -C "${clone}" diff --binary --full-index "${from}" "${to}" > "${work_dir}/update.patch"
git fetch --quiet --no-tags "${clone}" "${to}"
echo "${target}" > "${imported_file}"

message_file="${repo_root}/.git/IMPORT_MSG"
printf 'Update board from drone_test %s: %s\n\nUpstream commits since %s:\n%s\n' \
  "${short}" "${summary}" "${previous:0:7}" "${upstream_log}" > "${message_file}"

if [ ! -s "${work_dir}/update.patch" ]; then
  echo "No changes to the kept paths; recording the new upstream commit only."
elif ! git apply --3way --index "${work_dir}/update.patch"; then
  git add "${imported_file}"
  echo "Conflicts: resolve them, git add the files, then: git commit -F .git/IMPORT_MSG" >&2
  exit 1
fi
git add "${imported_file}"
git commit --quiet -F "${message_file}"
rm -f "${message_file}"
git log --oneline -1
