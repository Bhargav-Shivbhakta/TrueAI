# One-time GitHub setup for Windows (PowerShell). Requires GitHub CLI: winget install GitHub.cli
# Usage:  .\setup_github.ps1 -Repo TrueAI
param([string]$Repo = "TrueAI")
$ErrorActionPreference = "Stop"

gh auth status 2>$null; if ($LASTEXITCODE -ne 0) { gh auth login }
$owner = gh api user --jq .login

# 1. Create a PRIVATE repo and push this folder to it
gh repo create "$owner/$Repo" --private --source . --remote origin --push

# 2. Allow auto-merge, squash only, delete branches after merge
gh api -X PATCH "repos/$owner/$Repo" `
  -F allow_auto_merge=true -F allow_squash_merge=true -F allow_merge_commit=false `
  -F allow_rebase_merge=false -F delete_branch_on_merge=true | Out-Null

# 3. Protect main: changes go through a PR, and the "ci-passed" check must be green
$protection = @'
{
  "required_status_checks": { "strict": true, "contexts": ["ci-passed"] },
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
'@
$protection | gh api -X PUT "repos/$owner/$Repo/branches/main/protection" --input - | Out-Null

Write-Host "Done: https://github.com/$owner/$Repo"
Write-Host "Workflow: create a branch, push, open a PR - it merges by itself when tests pass."
