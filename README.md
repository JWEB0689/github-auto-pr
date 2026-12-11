# GitHub Auto PR Creator

Drop-in GitHub Actions workflow and zero-dependency Python script that opens **draft Pull Requests** automatically from:

- **GitHub Issues / Problems** — triggers when an issue is opened with or given the `auto-pr` label.
- **Workflow Action Failures** — triggers when a watched GitHub Actions workflow fails (skips its own runs and `auto-pr/*` branches to prevent loops).
- **Manual Runs** — run from the **Actions** tab with any `issue_number` or `workflow_run_id`.

## Setup

1. **Unzip** into the root of your repository so `.github/workflows/auto-pr.yml` and `scripts/auto_pr.py` are in place.
2. **Allow Actions to open PRs:** In your repo, go to **Settings → Actions → General → Workflow permissions** and enable **Allow GitHub Actions to create and approve pull requests**.
3. **Reuse your `GEMINI_API_KEY` secret:** The workflow reads `secrets.GEMINI_API_KEY` directly (matching `pr-agent`) and calls Google's [OpenAI-compatible Gemini endpoint](https://aistudio.google.com/docs/openai).
4. **Optional `AUTO_PR_TOKEN` secret (to allow `.github/workflows/*` fixes):** GitHub's default `GITHUB_TOKEN` cannot push edits to workflow files. Add a fine-grained PAT as repository secret `AUTO_PR_TOKEN` with **Contents (Read & write)**, **Pull requests (Read & write)**, **Workflows (Read & write)**, **Issues (Read-only)**, and **Actions (Read-only)**. Without it, the script cleanly skips `.github/workflows/*` edits and still fixes regular code files.
5. **Optional overrides** (under **Settings → Secrets and variables → Actions → Variables**):
   - `GEMINI_MODEL` — model ID (defaults to `gemini-2.5-flash`).
   - `GEMINI_BASE_URL` — defaults to `https://generativelanguage.googleapis.com/v1beta/openai`.
   - `AUTO_PR_DRAFT` — set to `false` to open ready-for-review PRs instead of drafts (defaults to `true`).
6. **Watch workflows:** `.github/workflows/auto-pr.yml` already watches `CI` (`.github/workflows/ci.yml`, which runs the unit tests below) and `PR-Agent + Sign-off`. To watch another workflow, add its exact `name:` value to the `workflow_run.workflows` list there. `Auto PR` itself is excluded.

## Monitoring Behavior

- When a watched workflow **fails** on any branch, Auto PR checks out that branch, asks the model for a root-cause fix (with failed-job logs and previously rejected attempts for context), syntax/test-verifies the patch, and opens a **draft PR** describing the failure and the suggested fix. It never verifies or pushes a patch that fails verification.
- **Loop prevention:** runs of `Auto PR` and failures on `auto-pr/*` branches are skipped, and a failure signature (workflow name + normalized first error line) dedupes repeat failures — the same error does not open a second PR.
- **Default-branch caveat:** `workflow_run` triggers only fire from the workflow file version on the default branch, so watchlist changes take effect after they merge to `master`. Manual re-runs from the Actions tab (`workflow_dispatch` with a run database ID, run number, or run URL) work from any branch.
- Set the `AUTO_PR_TEST_CMD` repository variable to a command that must pass before a fix PR is pushed (this repo sets it to the unit-test command below).

## Local Testing

```bash
python3 -m unittest discover -s scripts -p "test_*.py"
```

To test against a real issue or failed run without pushing a branch (requires `gh` CLI authenticated and `GEMINI_API_KEY` set):

```bash
ISSUE_NUMBER=12 python3 scripts/auto_pr.py --dry-run
```
