#!/usr/bin/env bash
# One-time GitHub setup for macOS/Linux. Requires GitHub CLI (brew install gh).
# Usage: ./setup_github.sh TrueAI
set -euo pipefail
REPO="${1:-TrueAI}"

gh auth status >/dev/null 2>&1 || gh auth login
OWNER="$(gh api user --jq .login)"

gh repo create "$OWNER/$REPO" --private --source . --remote origin --push

gh api -X PATCH "repos/$OWNER/$REPO" \
  -F allow_auto_merge=true -F allow_squash_merge=true -F allow_merge_commit=false \
  -F allow_rebase_merge=false -F delete_branch_on_merge=true >/dev/null

gh api -X PUT "repos/$OWNER/$REPO/branches/main/protection" --input - >/dev/null <<'JSON'
{
  "required_status_checks": { "strict": true, "contexts": ["ci-passed"] },
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON

echo "Done: https://github.com/$OWNER/$REPO"
echo "Workflow: create a branch, push, open a PR - it merges by itself when tests pass."
