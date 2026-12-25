#!/usr/bin/env bash
# The small packages that this run of pr-checks.yml builds, as a JSON list for the matrix of its job `package`.
#
# A push and a run started by hand: all of them. A pull request: those whose folder it changes; all of them when it
# changes pr-checks.yml, packages/series.mk or this script. A git error counts as changed. What the job does for one of
# them reads nothing else outside the package's own folder.
# caramos-app-center is always in the list: its tests read a file of caramos-ota too, they take a minute, and the list
# is never empty that way. GitHub refuses an empty matrix, and a job skipped with `if:` leaves a `skipped` check, which
# the merge gate takes for a failure.
# What is left out is said on stderr and in the run's summary. Runs in a checkout with fetch-depth 2: HEAD is the pull
# request's merge commit, HEAD^1 the branch it goes into.
set -euo pipefail

ALWAYS=(caramos-app-center)
WHEN_CHANGED=(caramos-business caramos-gtk-trim caramos-ky-so xfce4-caramos-plugin xfce4-panel xfce4-settings
  xfce4-taskmanager xfdesktop4)

build=("${ALWAYS[@]}") left_out=()
for package in "${WHEN_CHANGED[@]}"; do
  if [ "${GITHUB_EVENT_NAME:-}" = pull_request ] &&
      git diff --quiet HEAD^1 HEAD -- "packages/${package}" .github/workflows/pr-checks.yml \
        packages/series.mk .github/scripts/changed-packages.sh; then
    left_out+=("${package}")
  else
    build+=("${package}")
  fi
done

if [ "${#left_out[@]}" -gt 0 ]; then
  echo "Not built, this pull request changes nothing in them: ${left_out[*]}" |
    tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}" >&2
fi
list=$(printf '"%s",' "${build[@]}")
echo "[${list%,}]"
