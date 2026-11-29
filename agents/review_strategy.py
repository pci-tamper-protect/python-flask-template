"""When to spend Claude tokens on a PR review.

Azure OpenAI runs on free credits, so it reviews every PR first. Claude is
paid, and runs only when the Azure pass suggests the PR is worth it:

  value score   sum over Azure's candidate findings of a severity weight
                (CRITICAL 1.0, WARN 0.35, INFO 0.05), times 1.5 when the file
                is security-sensitive (auth, secrets, workflows, deploy,
                payments, dependencies, ...)
  escalate      when the score reaches REVIEW_ESCALATE_THRESHOLD (default 1.0:
                one CRITICAL, or about three WARNs)
  explore       REVIEW_EXPLORE_PERCENT (default 10) of the PRs below the
                threshold escalate anyway. Comparing what Claude finds on those
                with what it finds above the threshold is how pcioasis-ops
                agents/review_usage.py tunes the threshold.

Claude reviews on its own only when Azure is unavailable. Spend caps are
enforced outside this code: workspace rate limits and spend limits on the
Anthropic side; when Claude is refused for a limit, the Azure review is posted.

Every review comment carries its run's metrics in a hidden marker (see
metrics_marker), which the usage report reads. This module makes no API calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any

AZURE_ONLY = "azure_only"  # Azure review, Claude not called
AZURE_THEN_CLAUDE = "azure_then_claude"  # escalated: Claude grades Azure's pass
CLAUDE_ONLY = "claude_only"  # Azure unavailable
SKIP = "skip"  # no model credentials

SEVERITY_WEIGHT = {"CRITICAL": 1.0, "WARN": 0.35, "INFO": 0.05}
SENSITIVE_WEIGHT = 1.5
SENSITIVE_PATH = re.compile(
    r"auth|secret|token|passw|crypt|cert|key|iam|permission|polic|session|cookie|"
    r"cors|csp|payment|stripe|billing|sql|migration|\.github/workflows/|deploy|"
    r"dockerfile|requirements.*\.txt|package(-lock)?\.json|pyproject\.toml|\.tf$",
    re.IGNORECASE,
)
DEFAULT_THRESHOLD = 1.0
DEFAULT_EXPLORE_PERCENT = 10

# What Claude adds over Azure alone, for measuring whether it was worth it:
# each new CRITICAL is worth 3, each new WARN 1, each Azure false positive it
# removes 0.2. A run at or above HIGH_VALUE counts as a high-value escalation.
VALUE_NEW_CRITICAL = 3.0
VALUE_NEW_WARN = 1.0
VALUE_REJECTED = 0.2
HIGH_VALUE = 2.0

_MARKER_RE = re.compile(r"<!-- sdlc-review-metrics (\{.*?\}) -->", re.DOTALL)


@dataclass
class RunMetrics:
    """What one review run did, what it cost and what Claude added."""

    strategy: str
    diff_tokens: int = 0
    digest_mode: bool = False
    candidates: int = 0  # Azure candidate findings
    azure_score: float = 0.0
    threshold: float = DEFAULT_THRESHOLD
    explore_percent: float = DEFAULT_EXPLORE_PERCENT
    escalated: bool = False
    explored: bool = False  # escalated below the threshold, to measure
    confirmed: int = 0  # Azure candidates Claude kept
    rejected: int = 0  # Azure candidates Claude rejected
    claude_new: int = 0  # findings Claude added
    new_critical: int = 0
    new_warn: int = 0
    cost_usd: float = 0.0
    claude_error: str = ""  # e.g. RateLimitError when a workspace cap blocked it
    prior_runs: int = 0  # earlier runs on this PR that this comment replaced
    prior_cost_usd: float = 0.0  # their Claude cost, so spend survives edits
    seconds: float = 0.0
    models: dict[str, str] = field(default_factory=dict)
    reactions_up: int = 0  # filled in when read back from GitHub
    reactions_down: int = 0

    @property
    def claude_value(self) -> float:
        return (
            VALUE_NEW_CRITICAL * self.new_critical
            + VALUE_NEW_WARN * self.new_warn
            + VALUE_REJECTED * self.rejected
        )

    @property
    def rating(self) -> int:
        """Net 👍 minus 👎 people left on the review."""
        return self.reactions_up - self.reactions_down

    @property
    def high_value(self) -> bool:
        return self.escalated and self.claude_value >= HIGH_VALUE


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
    # The real marker is the last one: the review puts it after all other text.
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


def value_score(candidates: list[dict[str, Any]]) -> float:
    """How much an Azure pass suggests a closer (paid) look is worth it."""
    score = 0.0
    for candidate in candidates:
        weight = SEVERITY_WEIGHT.get(str(candidate.get("severity", "")).upper(), 0.05)
        if SENSITIVE_PATH.search(str(candidate.get("file", ""))):
            weight *= SENSITIVE_WEIGHT
        score += weight
    return round(score, 3)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def escalation_settings() -> tuple[float, float]:
    """(threshold, explore percent) from REVIEW_ESCALATE_THRESHOLD and
    REVIEW_EXPLORE_PERCENT, which the usage report tunes."""
    return (
        _env_float("REVIEW_ESCALATE_THRESHOLD", DEFAULT_THRESHOLD),
        _env_float("REVIEW_EXPLORE_PERCENT", DEFAULT_EXPLORE_PERCENT),
    )


def explore(seed: str, percent: float) -> bool:
    """Repeatable coin flip: the same commit gets the same answer."""
    digest = hashlib.sha256(seed.encode()).digest()
    return int.from_bytes(digest[:2], "big") % 10_000 < percent * 100


@dataclass
class Decision:
    strategy: str
    reason: str
    digest_mode: bool = False
    explored: bool = False


def initial_strategy(
    *, have_azure: bool, have_claude: bool, diff_tokens: int, claude_budget_tokens: int
) -> Decision:
    """Before any model runs: Azure first whenever it is available."""
    if have_azure:
        return Decision(AZURE_ONLY, "Azure first pass")
    if have_claude:
        reason = "Azure unavailable: Claude only"
        if diff_tokens > claude_budget_tokens:
            reason += f" (diff ~{diff_tokens} tokens is over budget; review is partial)"
        return Decision(CLAUDE_ONLY, reason)
    return Decision(SKIP, "no model credentials configured")


def escalation(
    score: float,
    *,
    have_claude: bool,
    threshold: float,
    explore_percent: float,
    seed: str,
    diff_tokens: int,
    claude_budget_tokens: int,
) -> Decision:
    """After the Azure pass: call Claude only when the pass looks high-value,
    or for the exploration share."""
    digest = diff_tokens > claude_budget_tokens
    if not have_claude:
        return Decision(AZURE_ONLY, f"value score {score:.2f}; no Claude credentials")
    if score >= threshold:
        return Decision(
            AZURE_THEN_CLAUDE,
            f"value score {score:.2f} >= threshold {threshold:.2f}",
            digest_mode=digest,
        )
    if explore(seed, explore_percent):
        return Decision(
            AZURE_THEN_CLAUDE,
            f"value score {score:.2f} < threshold {threshold:.2f}; escalated anyway "
            f"({explore_percent:g}% exploration, to measure what the threshold misses)",
            digest_mode=digest,
            explored=True,
        )
    return Decision(
        AZURE_ONLY,
        f"value score {score:.2f} < threshold {threshold:.2f}: Claude not needed",
    )
