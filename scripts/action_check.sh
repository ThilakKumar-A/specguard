#!/usr/bin/env bash
# Runs `specguard check` for the SpecGuard GitHub Action and posts the report as one PR comment.
# Inputs come in as environment variables (see action.yml), never interpolated into the script.
set -uo pipefail

MARKER="<!-- specguard-report -->"
out_dir="${RUNNER_TEMP:-/tmp}/specguard"
mkdir -p "$out_dir/screenshots"
report="$out_dir/specguard.md"
json="$out_dir/specguard.json"

# Which PR? (pull_request events carry it; deployment_status events from Vercel/Netlify do not)
pr="${SG_PR:-${SG_EVENT_PR:-}}"
base_branch="${SG_EVENT_BASE:-}"
if { [ -z "$pr" ] || [ -z "$base_branch" ]; } && [ -n "${GITHUB_REPOSITORY:-}" ] && [ -n "${SG_SHA:-}" ] && command -v gh >/dev/null; then
  info=$(gh api "repos/${GITHUB_REPOSITORY}/commits/${SG_SHA}/pulls" \
           --jq '[.[] | select(.state == "open")][0] | "\(.number) \(.base.ref)"' 2>/dev/null || true)
  if [ -n "$info" ] && [ "$info" != "null null" ]; then
    [ -z "$pr" ] && pr="${info%% *}"
    [ -z "$base_branch" ] && base_branch="${info#* }"
  fi
fi

base="${SG_BASE:-}"
if [ -z "$base" ]; then
  if [ -z "$base_branch" ]; then
    echo "::error::SpecGuard: could not tell the base branch. Set the 'base' input (e.g. origin/main)."
    echo "exit-code=2" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  git fetch --quiet --no-tags origin "+refs/heads/${base_branch}:refs/remotes/origin/${base_branch}" 2>/dev/null || true
  base="origin/${base_branch}"
fi

args=(check --base "$base" --screenshots "$out_dir/screenshots")
[ -n "${SG_SCREENS:-}" ] && args+=(--screens "$SG_SCREENS")
[ -n "${SG_PREVIEW_WAIT:-}" ] && args+=(--preview-wait "$SG_PREVIEW_WAIT")
[ "${SG_RUN_TESTS:-true}" != "true" ] && args+=(--no-tests)

specguard "${args[@]}" --out "$report"
code=$?
if [ -f "$report" ]; then
  first=$(head -n 1 "$report")
  case "$first" in
    "❌"*) verdict=fail ;;
    "⚠️"*) verdict=review ;;
    "✅"*) verdict=pass ;;
    *) verdict=unknown ;;
  esac
else
  printf '❌ **SpecGuard could not run**\n\nSee the job log for the error.\n' > "$report"
  verdict=error
fi

cat "$report" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
echo "verdict=$verdict" >> "$GITHUB_OUTPUT"
echo "report=$report" >> "$GITHUB_OUTPUT"
echo "exit-code=$code" >> "$GITHUB_OUTPUT"
if [ -n "$(ls -A "$out_dir/screenshots" 2>/dev/null)" ]; then
  echo "screenshots=$out_dir/screenshots" >> "$GITHUB_OUTPUT"
fi

# One comment per PR, updated in place on every push
if [ "${SG_COMMENT:-true}" = "true" ] && [ -n "$pr" ] && [ -n "${GITHUB_REPOSITORY:-}" ]; then
  body_file="$out_dir/comment.md"
  { echo "$MARKER"; cat "$report"; } > "$body_file"
  existing=$(gh api "repos/${GITHUB_REPOSITORY}/issues/${pr}/comments?per_page=100" \
               --jq "[.[] | select(.body | startswith(\"${MARKER}\"))][0].id" 2>/dev/null || true)
  payload="$out_dir/comment.json"
  python -c 'import json,sys; print(json.dumps({"body": open(sys.argv[1], encoding="utf-8").read()}))' "$body_file" > "$payload"
  if [ -n "$existing" ] && [ "$existing" != "null" ]; then
    gh api -X PATCH "repos/${GITHUB_REPOSITORY}/issues/comments/${existing}" --input "$payload" > /dev/null \
      || echo "::warning::SpecGuard could not update its PR comment (forks get a read-only token)."
  else
    gh api -X POST "repos/${GITHUB_REPOSITORY}/issues/${pr}/comments" --input "$payload" > /dev/null \
      || echo "::warning::SpecGuard could not comment on the PR (forks get a read-only token)."
  fi
fi
exit 0
