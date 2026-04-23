# Agents

Two-layer agent architecture:

```
pcioasis-ops/agents/sdlc_review.py   ← global, periodic
    Scans all repos, identifies drift, proposes updates to SDLC best practices

agents/pr_review.py                   ← local, per-PR (this file)
    Fetches current SDLC from pcioasis-ops, reviews PR diff, posts GitHub review
```

## pr_review.py

Runs on every PR via `.github/workflows/pr-review.yml`. Fetches the canonical
SDLC principles from `pcioasis-ops/docs/SDLC.md`, then uses Claude to review
the diff and post a structured review with CRITICAL / WARN / INFO findings.

```bash
# Dry-run locally against a PR
export ANTHROPIC_API_KEY=...
export GITHUB_TOKEN=...
python agents/pr_review.py --pr 42 --repo pci-tamper-protect/my-service --dry-run
```

The `SDLC_REF` env var (default: `main`) controls which version of the SDLC
doc is used. Pin to a tag in the workflow for stability.

## Adding Service-Specific Agents

Scripts here should be specific to this service's domain (e.g., `scan_agent.py`,
`crawl_agent.py`). If an agent turns out to be useful across multiple repos,
move it to `pcioasis-ops/agents/`.
