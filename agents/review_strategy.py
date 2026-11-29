"""Choose how to run a PR review, from what past reviews in this repo showed.

Strategies:
  azure_then_claude  Azure (on credits) reads the whole diff first and lists
                     candidate findings; Claude reviews with those candidates
                     and confirms or rejects each one.
  claude_only        Claude reviews the diff alone.
  azure_only         No Anthropic key: Azure's pass is the review.
  skip               No model credentials.

Every review comment carries its run's metrics (see metrics_marker). The next
run reads the recent ones and asks two questions:
  1. Is the Azure pass earning its place? Claude's verdicts grade it on every
     run: precision = confirmed / (confirmed + rejected), recall = confirmed /
     (confirmed + findings Claude added itself).
  2. Do people rate one strategy's reviews better? (thumbs up/down on the
     review comment)
Each strategy is judged on its own last STRATEGY_WINDOW runs, so one that now
only runs when explored still has enough samples and the choice stays put.
A fixed share of runs takes the other strategy so both keep getting measured.
A diff too big for Claude's budget always goes through Azure first, in digest
mode: Claude sees Azure's digest and the flagged files instead of everything.
This module makes no API calls so it can be tested on its own.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

AZURE_THEN_CLAUDE = "azure_then_claude"
CLAUDE_ONLY = "claude_only"
AZURE_ONLY = "azure_only"
SKIP = "skip"

STRATEGY_WINDOW = 10  # each strategy is judged on its own last N runs, so a
# strategy that now runs only when explored keeps a full sample
MIN_SAMPLES = 5  # runs of a strategy before its stats count
MIN_RATED = 3  # rated runs per strategy before reactions count
USEFUL_RECALL = 0.25  # Azure finds at least this share of what Claude keeps...
USEFUL_PRECISION = 0.5  # ...or at least half its candidates hold up
RATING_MARGIN = 0.5  # mean (up - down) difference that counts as a preference
EXPLORE_PERCENT = 15  # share of runs that try the other strategy

_MARKER_RE = re.compile(r"<!-- sdlc-review-metrics (\{.*?\}) -->", re.DOTALL)


@dataclass
class RunMetrics:
    """What one review run did and how its first pass held up."""

    strategy: str
    diff_tokens: int = 0
    digest_mode: bool = False
    candidates: int = 0  # Azure candidate findings
    confirmed: int = 0  # candidates Claude kept
    rejected: int = 0  # candidates Claude rejected
    claude_new: int = 0  # findings Claude added that Azure missed
    cost_usd: float = 0.0
    seconds: float = 0.0
    models: dict[str, str] = field(default_factory=dict)
    reactions_up: int = 0  # filled in when read back from GitHub
    reactions_down: int = 0

    @property
    def rated(self) -> bool:
        return self.reactions_up + self.reactions_down > 0

    @property
    def rating(self) -> int:
        return self.reactions_up - self.reactions_down


def metrics_marker(metrics: RunMetrics) -> str:
    """Hidden HTML comment that carries the run's metrics in the review."""
    data = asdict(metrics)
    data.pop("reactions_up")
    data.pop("reactions_down")
    return f"<!-- sdlc-review-metrics {json.dumps(data, sort_keys=True)} -->"


def parse_metrics(
    body: str, reactions: dict[str, Any] | None = None
) -> RunMetrics | None:
    """RunMetrics from a review comment body, or None if it has none."""
    # The real marker is the last one: render() puts it after all other text.
    matches = _MARKER_RE.findall(body or "")
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
        known = {k: v for k, v in data.items() if k in RunMetrics.__dataclass_fields__}
        metrics = RunMetrics(**known)
    except (ValueError, TypeError):
        return None
    reactions = reactions or {}
    metrics.reactions_up = int(reactions.get("+1", 0))
    metrics.reactions_down = int(reactions.get("-1", 0))
    return metrics


@dataclass
class Stats:
    runs: int
    precision: float | None
    recall: float | None
    rated: int
    mean_rating: float | None


def strategy_stats(history: Iterable[RunMetrics], strategy: str) -> Stats:
    runs = [m for m in history if m.strategy == strategy][:STRATEGY_WINDOW]
    confirmed = sum(m.confirmed for m in runs)
    rejected = sum(m.rejected for m in runs)
    new = sum(m.claude_new for m in runs)
    rated = [m for m in runs if m.rated]
    return Stats(
        runs=len(runs),
        precision=confirmed / (confirmed + rejected) if confirmed + rejected else None,
        recall=confirmed / (confirmed + new) if confirmed + new else None,
        rated=len(rated),
        mean_rating=sum(m.rating for m in rated) / len(rated) if rated else None,
    )


@dataclass
class Decision:
    strategy: str
    reason: str
    digest_mode: bool = False


def _explore(seed: str) -> bool:
    digest = hashlib.sha256(seed.encode()).digest()
    return int.from_bytes(digest[:2], "big") % 100 < EXPLORE_PERCENT


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def choose_strategy(
    history: list[RunMetrics],
    *,
    have_azure: bool,
    have_claude: bool,
    diff_tokens: int,
    claude_budget_tokens: int,
    seed: str,
) -> Decision:
    """Pick the strategy for this run. seed (repo, PR, head SHA) makes the
    exploration choice repeatable for the same commit."""
    if not have_azure and not have_claude:
        return Decision(SKIP, "no model credentials configured")
    if not have_claude:
        return Decision(AZURE_ONLY, "no Anthropic key: Azure's pass is the review")
    too_big = diff_tokens > claude_budget_tokens
    if not have_azure:
        reason = "no Azure key: Claude only"
        if too_big:
            reason += (
                f" (diff ~{diff_tokens} tokens is over the budget; review is partial)"
            )
        return Decision(CLAUDE_ONLY, reason)
    if too_big:
        return Decision(
            AZURE_THEN_CLAUDE,
            f"diff ~{diff_tokens} tokens is over Claude's {claude_budget_tokens}-token "
            "budget: Azure digests it first",
            digest_mode=True,
        )

    first = strategy_stats(history, AZURE_THEN_CLAUDE)
    solo = strategy_stats(history, CLAUDE_ONLY)

    preferred, why = AZURE_THEN_CLAUDE, "default: Azure first pass, Claude review"
    if first.runs >= MIN_SAMPLES:
        useful = (first.recall or 0) >= USEFUL_RECALL or (
            first.precision or 0
        ) >= USEFUL_PRECISION
        why = (
            f"Azure pass over {first.runs} runs: precision {_pct(first.precision)}, "
            f"recall {_pct(first.recall)}"
        )
        if not useful:
            preferred, why = CLAUDE_ONLY, why + ", not earning its place"
    if (
        first.rated >= MIN_RATED
        and solo.rated >= MIN_RATED
        and first.mean_rating is not None
        and solo.mean_rating is not None
        and abs(first.mean_rating - solo.mean_rating) >= RATING_MARGIN
    ):
        preferred = (
            AZURE_THEN_CLAUDE if first.mean_rating > solo.mean_rating else CLAUDE_ONLY
        )
        why = (
            f"people rate {preferred} higher "
            f"({first.mean_rating:+.1f} vs {solo.mean_rating:+.1f} for "
            f"{AZURE_THEN_CLAUDE} vs {CLAUDE_ONLY})"
        )

    if _explore(seed):
        other = CLAUDE_ONLY if preferred == AZURE_THEN_CLAUDE else AZURE_THEN_CLAUDE
        return Decision(other, f"exploring {other} to keep it measured (else: {why})")
    return Decision(preferred, why)
