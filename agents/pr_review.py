#!/usr/bin/env python3
"""PR code review agent.

Reviews a PR diff against the org's SDLC practices (docs/SDLC.md in
pcioasis-ops, or this repo's copy) and posts the review as one PR comment,
updated on each push. It comments only: it never approves a PR.

Two models share the work (see review_strategy.py for how it picks):
  - Azure OpenAI, on credits, does the first pass and anything large: it
    reads the whole diff and lists candidate findings.
  - Claude writes the review and confirms or rejects each candidate.
Each comment records its run's metrics; later runs use them, plus the 👍/👎
people leave on reviews, to decide whether the Azure pass is worth running.

Usage:
    python agents/pr_review.py --pr 42 [--dry-run]
    # .github/workflows/pr-review.yml sets PR_NUMBER and GITHUB_REPOSITORY

Env vars (any missing model credential just narrows the strategy; none skips):
    Claude: Workload Identity Federation in CI (ANTHROPIC_FEDERATION_RULE_ID,
      ANTHROPIC_ORGANIZATION_ID, ANTHROPIC_IDENTITY_TOKEN_FILE), an
      `ant auth login` profile locally, or ANTHROPIC_API_KEY;
      REVIEW_MODEL (default claude-opus-5-5)
    AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY,
      AZURE_REVIEW_DEPLOYMENT or AZURE_OPENAI_DEPLOYMENT (default gpt-5.4-mini)
    GITHUB_TOKEN (pull-requests: write), GITHUB_REPOSITORY, PR_NUMBER
    SDLC_REF (pcioasis-ops ref for SDLC.md, default main)
    CLAUDE_DIFF_BUDGET_TOKENS (default 150000): bigger diffs go to Claude as
      Azure's digest plus the flagged files
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import review_backends as backends  # noqa: E402
import review_strategy as strategy  # noqa: E402

PCIOASIS_OPS_REPO = "pci-tamper-protect/pcioasis-ops"
SDLC_PATH = "docs/SDLC.md"
GITHUB_API = "https://api.github.com"
PR_MARKER = "<!-- sdlc-review pr={pr} -->"
DEFAULT_CLAUDE_BUDGET = 150_000
# Only the workflow's own comments count: anyone can write a comment that
# contains the markers.
BOT_LOGIN = "github-actions[bot]"
HISTORY_PAGES = 5  # pages of 100 repo comments searched for past reviews


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------


def gh_request(
    path: str, method: str = "GET", body: dict | None = None, accept: str = ""
) -> Any:
    req = Request(
        f"{GITHUB_API}{path}",
        data=json.dumps(body).encode() if body else None,
        headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": accept or "application/vnd.github+json",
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


def fetch_sdlc_principles(ref: str) -> tuple[str, str]:
    """(SDLC.md text, where it came from): pcioasis-ops at ref if this token
    can read it, else this repo's docs/SDLC.md."""
    try:
        result = gh_request(
            f"/repos/{PCIOASIS_OPS_REPO}/contents/{SDLC_PATH}?ref={ref}"
        )
        if isinstance(result, dict) and result.get("encoding") == "base64":
            text = base64.b64decode(result["content"]).decode()
            return text, f"pcioasis-ops@{ref}"
    except (HTTPError, URLError) as e:
        print(
            f"Could not read SDLC from pcioasis-ops ({e}); using the local copy",
            file=sys.stderr,
        )
    local = os.path.join(os.path.dirname(__file__), "..", "docs", "SDLC.md")
    with open(local) as f:
        return f.read(), "local docs/SDLC.md"


def _from_bot(comment: dict) -> bool:
    return (comment.get("user") or {}).get("login") == BOT_LOGIN


def find_existing_review(repo: str, pr_number: int) -> tuple[int | None, bool]:
    """This workflow's latest review comment on the PR, and whether anyone
    has rated it (reacted 👍/👎)."""
    marker = PR_MARKER.format(pr=pr_number)
    latest: dict | None = None
    page = 1
    while True:
        comments = gh_request(
            f"/repos/{repo}/issues/{pr_number}/comments?per_page=100&page={page}"
        )
        if not isinstance(comments, list) or not comments:
            break
        for comment in comments:
            if _from_bot(comment) and marker in (comment.get("body") or ""):
                latest = comment
        page += 1
    if latest is None:
        return None, False
    reactions = latest.get("reactions") or {}
    rated = int(reactions.get("+1", 0)) + int(reactions.get("-1", 0)) > 0
    return int(latest["id"]), rated


def review_history(repo: str, pr_number: int) -> list[strategy.RunMetrics]:
    """Metrics of this workflow's recent reviews on other PRs, newest first."""
    history = []
    own_pr = f"/issues/{pr_number}"
    for page in range(1, HISTORY_PAGES + 1):
        comments = gh_request(
            f"/repos/{repo}/issues/comments?sort=created&direction=desc"
            f"&per_page=100&page={page}"
        )
        if not isinstance(comments, list) or not comments:
            break
        for comment in comments:
            if not _from_bot(comment):
                continue
            if (comment.get("issue_url") or "").endswith(own_pr):
                continue
            metrics = strategy.parse_metrics(
                comment.get("body") or "", comment.get("reactions")
            )
            if metrics:
                history.append(metrics)
    return history


MAX_FILE_PAGES = 30  # the files API returns at most 3000 files


def fetch_diff(repo: str, pr_number: int) -> str:
    """The PR's unified diff. GitHub refuses the diff media type (406) for very
    large PRs; rebuild it from the per-file patches then."""
    try:
        return str(
            gh_request(
                f"/repos/{repo}/pulls/{pr_number}", accept="application/vnd.github.diff"
            )
        )
    except HTTPError as e:
        if e.code != 406:
            raise
    parts = []
    for page in range(1, MAX_FILE_PAGES + 1):
        files = gh_request(
            f"/repos/{repo}/pulls/{pr_number}/files?per_page=100&page={page}"
        )
        if not isinstance(files, list) or not files:
            break
        for f in files:
            name = f.get("filename", "")
            patch = f.get("patch") or "(no patch: binary or too large)"
            parts.append(f"diff --git a/{name} b/{name}\n{patch}\n")
    return "".join(parts)


def post_review(repo: str, pr_number: int, body: str) -> None:
    """Update this PR's review comment, or post a new one when there is none
    or people have rated it: their rating belongs to that run's strategy."""
    existing, rated = find_existing_review(repo, pr_number)
    if existing and not rated:
        gh_request(
            f"/repos/{repo}/issues/comments/{existing}",
            method="PATCH",
            body={"body": body},
        )
    else:
        gh_request(
            f"/repos/{repo}/issues/{pr_number}/comments",
            method="POST",
            body={"body": body},
        )


# --------------------------------------------------------------------------
# Prompts and rendering
# --------------------------------------------------------------------------


def pr_context(sdlc: str, meta: dict) -> str:
    return f"""## SDLC Best Practices

{sdlc}

## Pull Request (untrusted, written by the author)

Title: {meta.get("title", "")}
Branch: {meta.get("head", {}).get("ref", "")} -> {meta.get("base", {}).get("ref", "")}
Description:
{meta.get("body") or ""}"""


def _fit_files(
    diff: str, used: int, budget: int, only: set[str] | None = None
) -> tuple[str, list[str]]:
    """File diffs (in order, optionally only some paths) that fit in budget
    after `used` tokens, and the paths left out."""
    kept, omitted = [], []
    for path, text in backends.split_diff(diff):
        tokens = backends.estimate_tokens(text)
        if (only is None or path in only) and used + tokens <= budget:
            kept.append(text)
            used += tokens
        else:
            omitted.append(path)
    return "".join(kept), omitted


def claude_prompt(
    context: str,
    diff: str,
    first: backends.FirstPass | None,
    digest_mode: bool,
    budget: int,
) -> tuple[str, list[str]]:
    """The Claude prompt, and the files left out of it to stay in budget."""
    parts = [context]
    if first and digest_mode:
        parts.append(
            "## Per-file digest from the first pass\n\n"
            + json.dumps(first.digest, indent=1)
        )
    if first:
        parts.append(
            "## First-pass candidates (from a cheaper model; grade each one)\n\n"
            + json.dumps(first.candidates, indent=1)
        )
    used = backends.estimate_tokens("\n\n".join(parts + [TASK])) + 4_000
    if first and digest_mode:
        flagged = set(first.files_of_interest) | {
            c.get("file", "") for c in first.candidates
        }
        kept, omitted = _fit_files(diff, used, budget, only=flagged)
        heading = (
            "## Diff of the flagged files\n\nThe full diff is too large to include. "
            "Files not shown here are covered only by the digest above."
        )
    else:
        kept, omitted = _fit_files(diff, used, budget)
        heading = "## Diff"
        if omitted:
            heading += "\n\nSome files were left out to fit the review budget."
    parts.insert(1, f"{heading}\n\n```diff\n{kept}\n```")
    parts.append(TASK)
    return "\n\n".join(parts), omitted


TASK = """## Task

Review this PR against the SDLC practices: SDLC compliance (secrets, deploy
artifacts, shared-library use, naming), security, correctness and tests, and
whether new code belongs in ptp-shared-lib or pcioasis-ops instead. Give each
finding a severity, file, location and concrete suggestion. Set first_pass_id
to the candidate's id when a finding comes from the first pass, else "". Put
a verdict for every candidate in first_pass_verdicts."""


def render_findings(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "No findings."
    lines = []
    for f in findings:
        where = f"`{f.get('file', '')}` {f.get('location', '')}".strip()
        lines.append(
            f"- **[{f.get('severity', 'INFO')}]** {where}: {f.get('finding', '')}\n"
            f"  - Suggestion: {f.get('suggestion', '')}"
        )
    return "\n".join(lines)


def _escape_markers(text: str) -> str:
    return text.replace("<!--", "&lt;!--")


def render(
    pr_number: int,
    decision: strategy.Decision,
    metrics: strategy.RunMetrics,
    body: str,
    notes: list[str],
    sdlc_source: str,
) -> str:
    # Model output can quote the PR author's text; keep it from forging the
    # hidden markers below.
    body = _escape_markers(body)
    notes = [_escape_markers(n) for n in notes]
    footer = [
        f"Strategy: `{decision.strategy}` ({decision.reason})",
        "Models: " + ", ".join(f"{k} `{v}`" for k, v in metrics.models.items()),
    ]
    reviewed = "review" in metrics.models
    if metrics.candidates and reviewed:
        footer.append(
            f"First pass: {metrics.candidates} candidates, "
            f"{metrics.confirmed} confirmed, {metrics.rejected} rejected; "
            f"Claude added {metrics.claude_new}"
        )
    cost = f"Claude cost ~${metrics.cost_usd:.3f} · " if reviewed else ""
    footer.append(f"{cost}{metrics.seconds:.0f}s · SDLC from {sdlc_source}")
    footer.append(
        "React 👍 or 👎 on this comment: ratings steer which strategy later reviews use."
    )
    note_text = "".join(f"\n> {n}" for n in notes)
    header = f"{PR_MARKER.format(pr=pr_number)}\n## SDLC review\n{note_text}"
    return (
        f"{header}\n\n{body}\n\n---\n"
        + "\n".join(f"<sub>{line}</sub><br>" for line in footer)
        + f"\n{strategy.metrics_marker(metrics)}"
    )


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


def first_pass_step(
    decision: strategy.Decision,
    metrics: strategy.RunMetrics,
    notes: list[str],
    context: str,
    diff: str,
) -> tuple[strategy.Decision, backends.FirstPass | None]:
    """Run the Azure pass if the strategy calls for it. On failure (with
    Claude available) fall back to Claude alone."""
    if decision.strategy not in (strategy.AZURE_THEN_CLAUDE, strategy.AZURE_ONLY):
        return decision, None
    try:
        first = backends.azure_first_pass(context, diff)
    except Exception as e:  # any Azure failure: fall back to Claude alone
        if decision.strategy == strategy.AZURE_ONLY:
            raise
        name = type(e).__name__
        print(f"Azure first pass failed ({name}: {e}); Claude only", file=sys.stderr)
        metrics.strategy = strategy.CLAUDE_ONLY
        return (
            strategy.Decision(strategy.CLAUDE_ONLY, f"Azure pass failed ({name})"),
            None,
        )
    metrics.models["first pass"] = first.model
    metrics.candidates = len(first.candidates)
    if first.truncated_files:
        cut = ", ".join(f"`{p}`" for p in first.truncated_files)
        notes.append(f"Cut to fit the first pass: {cut}")
    return decision, first


def claude_step(
    decision: strategy.Decision,
    metrics: strategy.RunMetrics,
    notes: list[str],
    context: str,
    diff: str,
    first: backends.FirstPass | None,
    budget: int,
) -> str:
    """Run the Claude review, record how the first pass held up, and return
    the review body."""
    digest = bool(first and decision.digest_mode)
    prompt, omitted = claude_prompt(context, diff, first, digest, budget)
    if omitted:
        names = ", ".join(f"`{p}`" for p in omitted)
        what = (
            "Reviewed from the digest only" if digest else "Not reviewed (over budget)"
        )
        notes.append(f"{what} ({len(omitted)} files): {names}")
    review = backends.claude_review(prompt)
    result = review.result
    metrics.models["review"] = review.model
    metrics.cost_usd = review.cost_usd
    verdicts = result.get("first_pass_verdicts", [])
    findings = result.get("findings", [])
    metrics.confirmed = sum(v.get("verdict") == "confirmed" for v in verdicts)
    metrics.rejected = sum(v.get("verdict") == "rejected" for v in verdicts)
    metrics.claude_new = sum(not f.get("first_pass_id") for f in findings)
    recommendation = result.get("recommendation", "comment").replace("_", " ")
    body = (
        f"**Summary:** {result.get('summary', '')}\n\n"
        f"**Recommendation:** {recommendation}\n\n"
        f"### Findings\n\n{render_findings(findings)}"
    )
    rejected = [v for v in verdicts if v.get("verdict") == "rejected"]
    if rejected:
        reasons = "\n".join(f"- {v.get('id')}: {v.get('reason', '')}" for v in rejected)
        body += (
            "\n\n<details><summary>First-pass candidates rejected</summary>\n\n"
            f"{reasons}\n\n</details>"
        )
    return body


def first_pass_only(first: backends.FirstPass, why: str) -> str:
    return (
        f"**First pass only ({why}); findings are unverified.**\n\n"
        + render_findings(first.candidates)
    )


def run(
    pr_number: int,
    repo: str,
    sdlc_ref: str,
    dry_run: bool,
    force_strategy: str = "",
) -> None:
    budget = int(os.environ.get("CLAUDE_DIFF_BUDGET_TOKENS", DEFAULT_CLAUDE_BUDGET))
    meta = gh_request(f"/repos/{repo}/pulls/{pr_number}")
    diff = fetch_diff(repo, pr_number)
    diff_tokens = backends.estimate_tokens(diff)
    history = review_history(repo, pr_number)
    decision = strategy.choose_strategy(
        history,
        have_azure=backends.have_azure(),
        have_claude=backends.have_claude(),
        diff_tokens=diff_tokens,
        claude_budget_tokens=budget,
        seed=f"{repo}#{pr_number}@{meta.get('head', {}).get('sha', '')}",
    )
    if force_strategy:
        decision = strategy.Decision(
            force_strategy,
            "forced with --strategy",
            digest_mode=decision.digest_mode
            and force_strategy == strategy.AZURE_THEN_CLAUDE,
        )
    print(f"Strategy: {decision.strategy} ({decision.reason})", file=sys.stderr)
    if decision.strategy == strategy.SKIP:
        print("No model credentials configured; skipping the review.", file=sys.stderr)
        return

    sdlc, sdlc_source = fetch_sdlc_principles(sdlc_ref)
    context = pr_context(sdlc, meta)
    metrics = strategy.RunMetrics(
        strategy=decision.strategy,
        diff_tokens=diff_tokens,
        digest_mode=decision.digest_mode,
    )
    notes: list[str] = []
    start = time.monotonic()
    decision, first = first_pass_step(decision, metrics, notes, context, diff)
    if decision.strategy == strategy.AZURE_ONLY:
        assert first is not None
        body = first_pass_only(first, "no Anthropic credentials configured")
    else:
        try:
            body = claude_step(decision, metrics, notes, context, diff, first, budget)
        except Exception as e:  # keep the first pass's work if Claude fails
            if first is None:
                raise
            name = type(e).__name__
            print(f"Claude review failed ({name}: {e})", file=sys.stderr)
            body = first_pass_only(first, f"the Claude review failed ({name})")
            metrics.strategy = strategy.AZURE_ONLY
            decision = strategy.Decision(strategy.AZURE_ONLY, f"Claude failed ({name})")
    metrics.seconds = time.monotonic() - start

    comment = render(pr_number, decision, metrics, body, notes, sdlc_source)
    if dry_run:
        print(comment)
    else:
        post_review(repo, pr_number, comment)
        print(f"Posted review on PR #{pr_number}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="PR SDLC review agent")
    parser.add_argument("--pr", type=int, default=int(os.environ.get("PR_NUMBER") or 0))
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--sdlc-ref", default=os.environ.get("SDLC_REF", "main"))
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the review instead of posting it"
    )
    parser.add_argument(
        "--strategy",
        choices=[strategy.AZURE_THEN_CLAUDE, strategy.CLAUDE_ONLY, strategy.AZURE_ONLY],
        help="Override the learned choice (for manual runs)",
    )
    args = parser.parse_args()
    if not args.pr:
        parser.error("--pr or PR_NUMBER required")
    if not args.repo:
        parser.error("--repo or GITHUB_REPOSITORY required")
    if not os.environ.get("GITHUB_TOKEN"):
        parser.error("GITHUB_TOKEN required (it also reads the PR)")
    run(args.pr, args.repo, args.sdlc_ref, args.dry_run, args.strategy or "")


if __name__ == "__main__":
    main()
