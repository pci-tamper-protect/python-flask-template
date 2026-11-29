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

Azure OpenAI (`gpt-5.4-mini`, free credits) reviews every PR. Claude
(`claude-opus-5-5`, paid) runs only when the Azure pass is worth a closer look:

- **Value score:** each Azure finding adds CRITICAL 1.0, WARN 0.35 or INFO
  0.05, times 1.5 when its file is security-sensitive (auth, secrets,
  workflows, deploy, payments, dependencies).
- **Escalation:** at `REVIEW_ESCALATE_THRESHOLD` (default 1.0, roughly one
  CRITICAL or three WARNs), Claude reviews the PR, confirms or rejects each
  Azure finding, and adds what Azure missed.
- **Exploration:** `REVIEW_EXPLORE_PERCENT` (default 10) of lower-scoring PRs
  escalate anyway, so we can measure what the threshold misses.
- **Caps:** spending stops at the Anthropic workspace limits. When Claude is
  refused, the Azure review is posted.

Every comment records its run's metrics: score, whether it escalated, what
Claude added (new CRITICAL/WARN findings, Azure false positives removed),
cost, and the running total for the PR. pcioasis-ops `agents/review_usage.py`
reads them across the org to report spend against the $10/day, $20/week and
$50/month budgets, and to recommend the threshold.

Claude access in CI is keyless. The workflow exchanges the run's GitHub OIDC
token through Workload Identity Federation, using a rule that matches only this
repo's `pull_request` runs. pcioasis-ops `anthropic/wif-pr-review.py` creates
the rule and sets the `ANTHROPIC_FEDERATION_RULE_ID` and
`ANTHROPIC_ORGANIZATION_ID` repo variables. Azure needs the
`AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` secrets. The optional
variable `AZURE_REVIEW_DEPLOYMENT` overrides the Azure deployment, and
`REVIEW_MODEL` overrides the Claude model.

```bash
# Dry run against a PR (prints the comment instead of posting it). Claude uses
# your `ant auth login` profile; --strategy forces a path instead of the
# learned choice.
GITHUB_TOKEN=$(gh auth token) python agents/pr_review.py \
  --pr 42 --repo pci-tamper-protect/my-service --dry-run [--strategy azure_then_claude]
```

Load Azure keys from Secret Manager rather than pasting them into a shell. `SDLC_REF` (default `main`) selects the
SDLC.md version; pin it to a tag in the workflow for stability.

## Adding Service-Specific Agents

Scripts here should be specific to this service's domain (e.g., `scan_agent.py`,
`crawl_agent.py`). If an agent turns out to be useful across multiple repos,
move it to `pcioasis-ops/agents/`.
