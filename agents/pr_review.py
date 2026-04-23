#!/usr/bin/env python3
"""PR code review agent.

Fetches the current SDLC best practices from pcioasis-ops and reviews a PR
diff against them, then posts a structured review via the GitHub API.

Usage:
    # Run manually against a PR
    python agents/pr_review.py --pr 42

    # Typically invoked by .github/workflows/pr-review.yml
    PR_NUMBER=42 GITHUB_REPOSITORY=pci-tamper-protect/my-service python agents/pr_review.py

Required env vars:
    ANTHROPIC_API_KEY
    GITHUB_TOKEN          (needs pull-requests: write, contents: read)
    GITHUB_REPOSITORY     (e.g. pci-tamper-protect/my-service)

Optional env vars:
    PR_NUMBER             (override CLI arg)
    SDLC_REF              (pcioasis-ops git ref to fetch SDLC from, default: main)
    REVIEW_MODEL          (default: claude-sonnet-4-6)
"""

import argparse
import json
import os
import sys
from urllib.request import Request, urlopen
from urllib.error import HTTPError


PCIOASIS_OPS_REPO = "pci-tamper-protect/pcioasis-ops"
SDLC_PATH = "docs/SDLC.md"
GITHUB_API = "https://api.github.com"


def gh_request(path: str, method: str = "GET", body: dict | None = None) -> dict | list | str:
    token = os.environ["GITHUB_TOKEN"]
    url = f"{GITHUB_API}{path}"
    data = json.dumps(body).encode() if body else None
    req = Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
        method=method,
    )
    with urlopen(req) as resp:
        content = resp.read().decode()
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content


def fetch_sdlc_principles(ref: str = "main") -> str:
    """Fetch SDLC.md from pcioasis-ops at the given ref."""
    try:
        result = gh_request(f"/repos/{PCIOASIS_OPS_REPO}/contents/{SDLC_PATH}?ref={ref}")
        if isinstance(result, dict) and result.get("encoding") == "base64":
            import base64
            return base64.b64decode(result["content"]).decode()
        return str(result)
    except HTTPError as e:
        if e.code == 404:
            # Fall back to the local copy in this repo
            local = os.path.join(os.path.dirname(__file__), "..", "docs", "SDLC.md")
            if os.path.exists(local):
                print(f"Warning: could not fetch SDLC from pcioasis-ops ({e}), using local copy", file=sys.stderr)
                with open(local) as f:
                    return f.read()
        raise


def fetch_pr_diff(repo: str, pr_number: int) -> str:
    """Fetch the unified diff for a PR."""
    token = os.environ["GITHUB_TOKEN"]
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    req = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github.diff",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urlopen(req) as resp:
        return resp.read().decode()


def fetch_pr_metadata(repo: str, pr_number: int) -> dict:
    result = gh_request(f"/repos/{repo}/pulls/{pr_number}")
    assert isinstance(result, dict)
    return result


def build_review_prompt(sdlc: str, pr_meta: dict, diff: str) -> str:
    title = pr_meta.get("title", "")
    body = pr_meta.get("body", "") or ""
    base = pr_meta.get("base", {}).get("ref", "main")
    head = pr_meta.get("head", {}).get("ref", "")

    # Cap diff at ~8k chars to stay within context budget
    diff_excerpt = diff[:8000] + ("\n... (diff truncated)" if len(diff) > 8000 else "")

    return f"""You are a senior engineer at pci-tamper-protect doing a code review.

## SDLC Best Practices

{sdlc}

## Pull Request

**Title:** {title}
**Branch:** {head} → {base}
**Description:**
{body}

## Diff

```diff
{diff_excerpt}
```

## Review Task

Review this PR against the SDLC best practices above. Focus on:

1. **SDLC compliance** — Does the change follow org conventions? (secrets handling, deploy artifacts, shared library usage, naming, framework choice)
2. **Security** — Any plaintext secrets, missing input validation, overly broad CORS, insecure patterns?
3. **Code quality** — Missing type hints, test coverage gaps, logic bugs, overly complex code?
4. **Architecture** — Should any new code go to ptp-shared-lib or pcioasis-ops instead of this repo?

Output format:
- Start with a one-paragraph **Summary** (overall assessment, approve/request-changes recommendation)
- Then a **Findings** section: bulleted list, each item as `[CRITICAL|WARN|INFO] <finding>` with a concrete suggestion
- Keep it concise — a reviewer should be able to act on each finding immediately
- If nothing significant to flag, say so clearly rather than padding the review
"""


def post_review(repo: str, pr_number: int, review_body: str, approve: bool) -> None:
    event = "APPROVE" if approve else "COMMENT"
    gh_request(
        f"/repos/{repo}/pulls/{pr_number}/reviews",
        method="POST",
        body={"body": review_body, "event": event},
    )


def run(pr_number: int, repo: str, sdlc_ref: str, model: str, dry_run: bool) -> None:
    import anthropic

    print(f"Fetching SDLC from pcioasis-ops @ {sdlc_ref}...", file=sys.stderr)
    sdlc = fetch_sdlc_principles(sdlc_ref)

    print(f"Fetching PR #{pr_number} from {repo}...", file=sys.stderr)
    pr_meta = fetch_pr_metadata(repo, pr_number)
    diff = fetch_pr_diff(repo, pr_number)

    prompt = build_review_prompt(sdlc, pr_meta, diff)

    print(f"Running review with {model}...", file=sys.stderr)
    client = anthropic.Anthropic()
    message = client.messages.create(
        model=model,
        max_tokens=2048,
        system="You are a precise, helpful code reviewer. Be direct and actionable.",
        messages=[{"role": "user", "content": prompt}],
    )
    review_text = message.content[0].text

    # Detect whether to approve (no CRITICAL findings)
    approve = "[CRITICAL]" not in review_text

    review_footer = (
        f"\n\n---\n*Review by SDLC agent · model: `{model}` · "
        f"SDLC ref: `{sdlc_ref}` · "
        f"[pcioasis-ops SDLC](https://github.com/{PCIOASIS_OPS_REPO}/blob/{sdlc_ref}/{SDLC_PATH})*"
    )

    full_review = review_text + review_footer

    if dry_run:
        print(full_review)
    else:
        post_review(repo, pr_number, full_review, approve)
        action = "approved" if approve else "requested changes on"
        print(f"Posted review ({action} PR #{pr_number})", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="PR SDLC review agent")
    parser.add_argument("--pr", type=int, default=int(os.environ.get("PR_NUMBER", 0)))
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--sdlc-ref", default=os.environ.get("SDLC_REF", "main"))
    parser.add_argument("--model", default=os.environ.get("REVIEW_MODEL", "claude-sonnet-4-6"))
    parser.add_argument("--dry-run", action="store_true", help="Print review without posting")
    args = parser.parse_args()

    if not args.pr:
        parser.error("--pr or PR_NUMBER env var required")
    if not args.repo:
        parser.error("--repo or GITHUB_REPOSITORY env var required")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        parser.error("ANTHROPIC_API_KEY env var required")
    if not os.environ.get("GITHUB_TOKEN") and not args.dry_run:
        parser.error("GITHUB_TOKEN env var required (or use --dry-run)")

    run(args.pr, args.repo, args.sdlc_ref, args.model, args.dry_run)


if __name__ == "__main__":
    main()
