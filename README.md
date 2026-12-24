# GitHub Auto PR Creator

Drop-in GitHub Actions reusable workflow and zero-dependency Python engine designed to work alongside **Gemini Muse (`pr-agent`)**. Opens ready-for-review Pull Requests automatically (entering the Gemini Muse review → autofix → auto-merge loop) from:

- **GitHub Issues / Problems** — triggers when an issue is opened with or labeled `auto-pr` / `autofix`, or when the repository owner comments `/auto-pr` on an open issue.
- **Workflow Action Failures** — triggers when a watched real CI workflow (`CI`, `CodeQL Advanced`, etc.) fails on the default branch (skips bot workflows and `auto-pr/*` branches to prevent loops).
- **Manual Runs** — run from the **Actions** tab (`workflow_dispatch`) with any `issue_number` or `workflow_run_id` (database ID, run number, or run URL).

## Gemini Muse Parity

- **Reusable workflow architecture** — `.github/workflows/auto-pr.yml` is a thin caller stub (matching `.github/workflows/pr-agent-repo-trigger.yml`) that delegates to `.github/workflows/reusable_auto_pr.yml`.
- **Manifest router + Gemini fallback chain** — tries `MANIFEST_AGENT_URL` / `MANIFEST_AGENT_KEY` first when configured, then falls back to direct Gemini (`gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-flash-lite-latest`) with retries on transient HTTP errors (`429`, `500`, `502`, `503`) and network timeouts.
- **Unified loop integration** — PRs open non-draft by default so Gemini Muse reviews them immediately, auto-fix repairs findings/failing checks, and auto-merge lands them when green (`/auto-merge off` opts out).

## Setup

1. **Add the workflows:** Keep `.github/workflows/auto-pr.yml`, `.github/workflows/reusable_auto_pr.yml`, and `scripts/auto_pr.py` in your repository — or call `JWEB0689/github-auto-pr/.github/workflows/reusable_auto_pr.yml@master` from a thin caller stub in any other repo.
2. **Allow Actions to open PRs:** In your repo, go to **Settings → Actions → General → Workflow permissions** and enable **Allow GitHub Actions to create and approve pull requests**.
3. **Reuse your Gemini Muse secrets:**
   - `GEMINI_API_KEY` — Google AI Studio key (calls native Gemini `generateContent` API by default).
   - `MANIFEST_AGENT_URL` & `MANIFEST_AGENT_KEY` *(optional)* — self-hosted Manifest LLM router tried first before falling back to direct Gemini.
4. **Optional `AUTO_PR_TOKEN` secret:** A fine-grained PAT with **Contents (Read & write)**, **Pull requests (Read & write)**, **Workflows (Read & write)**, **Issues (Read-only)**, and **Actions (Read-only)**. Setting it enables two things GitHub's built-in `GITHUB_TOKEN` blocks:
   - Editing files under `.github/workflows/*` (without it, workflow edits are skipped cleanly while regular code fixes still apply).
   - Triggering downstream workflows (`CI`, `CodeQL Advanced`, `PR-Agent + Sign-off`) automatically when Auto PR opens a Pull Request.
5. **Optional repository variables** (**Settings → Secrets and variables → Actions → Variables**):
   - `GEMINI_MODEL` — primary model ID (defaults to `gemini-4-hydrogen`).
   - `GEMINI_FALLBACK_MODELS` — comma-separated fallback model IDs (defaults to `gemini-3.8-flash,gemini-flash-lite-latest`).
   - `GEMINI_SERVICE_TIER` — optional Gemini `serviceTier` value.
   - `GEMINI_BASE_URL` — optional custom OpenAI-compatible base URL (leave blank to use native Gemini `generateContent`).
   - `AUTO_PR_DRAFT` — set to `true` to open draft PRs instead of ready-for-review PRs (defaults to `false`).
   - `AUTO_PR_TEST_CMD` — verification command that must pass before a fix PR is pushed (this repo sets `python3 -m unittest discover -s scripts -p "test_*.py"`).
6. **Watch real CI workflows only:** `.github/workflows/auto-pr.yml` watches `CI` and `CodeQL Advanced`. Bot workflows (`PR-Agent`, `Auto-Fixer`, `Auto-PR`, `Improve`) are intentionally excluded to avoid loops.

## Monitoring & Safety Behavior

- When a watched workflow **fails** on the default branch, Auto PR checks out the failed commit, gathers failed-job logs and previously rejected `auto-pr/*` attempts, asks the LLM for a root-cause fix, syntax/test-verifies the patch (with one self-correction pass and clean rollback on failure), stages only the modified files, and opens/updates a PR.
- **Loop prevention & deduplication:** bot workflows and `auto-pr/*` branches are skipped, failure signatures (workflow name + normalized first error line) dedupe repeat failures, and issues receive `auto-pr-attempted` (or `needs-human` if verification fails twice).
- **Default-branch caveat:** `workflow_run` triggers fire from the workflow version on the default branch (`master`). Manual `workflow_dispatch` runs work from any branch.

## Local Testing

```bash
python3 -m unittest discover -s scripts -p "test_*.py" -v
```

To test against a real issue or failed run without pushing a branch (requires `gh` CLI authenticated and `GEMINI_API_KEY` or Manifest credentials set):

```bash
ISSUE_NUMBER=12 python3 scripts/auto_pr.py --dry-run
```
