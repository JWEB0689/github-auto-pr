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
6. **Set watched workflows:** In `.github/workflows/auto-pr.yml`, update `workflows: ["CI"]` to the exact `name:` values of the workflows you want auto-remediated.

## Local Testing

```bash
python3 -m unittest scripts/test_auto_pr.py
```

To test against a real issue or failed run without pushing a branch (requires `gh` CLI authenticated and `GEMINI_API_KEY` set):

```bash
ISSUE_NUMBER=12 python3 scripts/auto_pr.py --dry-run
```
