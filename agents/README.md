# Agents

Two-layer agent architecture:

```
pcioasis-ops/agents/sdlc_review.py   ← global, periodic
    Scans all repos, identifies drift, proposes updates to SDLC best practices

agents/pr_review.py                   ← local, per-PR (this file)
    Reviews each PR diff against SDLC.md (Azure first pass + Claude review)
```

## pr_review.py

Runs on every PR via `.github/workflows/pr-review.yml` and reviews the diff
against `pcioasis-ops/docs/SDLC.md` (or `docs/SDLC.md` here when that can't be
read). It posts one PR comment, updated on each push. It only comments and
never approves.

Two models share the work:

| Stage | Model | Job |
|---|---|---|
| First pass | Azure OpenAI (`gpt-5.4-mini`, on credits) | Reads the whole diff, in chunks if large, and lists candidate findings plus a per-file digest. Favours recall. |
| Review | Claude (`claude-opus-5-5`) | Writes the review and marks each candidate confirmed or rejected. |

`review_strategy.py` picks one of `azure_then_claude`, `claude_only`,
`azure_only` or `skip` for each run, and grades itself as it goes:

- Every comment carries its run's metrics in a hidden marker: strategy, diff
  size, candidates, how many Claude confirmed, rejected or added, cost and time.
- The next run reads the last 30 reviews in the repo. If the Azure pass's
  precision and recall show it isn't helping, the agent drops it. If people's
  👍/👎 on the comments favour one strategy, the agent uses that one.
- 15% of runs try the other strategy so both stay measured.
- A diff over `CLAUDE_DIFF_BUDGET_TOKENS` (150K) always goes through Azure
  first. Claude then gets the digest plus the flagged files, and the comment
  lists any files reviewed from the digest only.
- A missing key narrows the choice (`azure_only` or `claude_only`), and with
  no keys at all the job skips.

Secrets: `ANTHROPIC_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`.
The optional variable `AZURE_REVIEW_DEPLOYMENT` overrides the Azure
deployment, and `REVIEW_MODEL` overrides the Claude model.

```bash
# Dry run against a PR (prints the comment instead of posting it)
GITHUB_TOKEN=$(gh auth token) python agents/pr_review.py \
  --pr 42 --repo pci-tamper-protect/my-service --dry-run
```

Model keys come from the environment, so load them from Secret Manager rather
than pasting them into a shell. `SDLC_REF` (default `main`) selects the
SDLC.md version; pin it to a tag in the workflow for stability.

## Adding Service-Specific Agents

Scripts here should be specific to this service's domain (e.g., `scan_agent.py`,
`crawl_agent.py`). If an agent turns out to be useful across multiple repos,
move it to `pcioasis-ops/agents/`.
