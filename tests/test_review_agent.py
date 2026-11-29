"""Tests for the PR review agent's strategy and plumbing (no model calls)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agents"))

import pr_review  # noqa: E402
import review_backends as backends  # noqa: E402
import review_strategy as s  # noqa: E402

BUDGET = 150_000


def choose(history, azure=True, claude=True, tokens=1_000, seed="never-explore"):
    return s.choose_strategy(
        history,
        have_azure=azure,
        have_claude=claude,
        diff_tokens=tokens,
        claude_budget_tokens=BUDGET,
        seed=seed,
    )


@pytest.fixture(autouse=True)
def no_exploration(monkeypatch):
    monkeypatch.setattr(s, "_explore", lambda seed: seed == "explore")


def runs(strategy, n, **fields):
    return [s.RunMetrics(strategy=strategy, **fields) for _ in range(n)]


class TestCredentials:
    def test_none_skips(self):
        assert choose([], azure=False, claude=False).strategy == s.SKIP

    def test_azure_only(self):
        assert choose([], claude=False).strategy == s.AZURE_ONLY

    def test_claude_only(self):
        assert choose([], azure=False).strategy == s.CLAUDE_ONLY


class TestChoice:
    def test_default_is_azure_first(self):
        assert choose([]).strategy == s.AZURE_THEN_CLAUDE

    def test_large_diff_uses_digest(self):
        decision = choose(runs(s.AZURE_THEN_CLAUDE, 10), tokens=BUDGET + 1)
        assert decision.strategy == s.AZURE_THEN_CLAUDE
        assert decision.digest_mode

    def test_large_diff_ignores_exploration(self):
        assert choose([], tokens=BUDGET + 1, seed="explore").digest_mode

    def test_useless_first_pass_is_dropped(self):
        history = runs(s.AZURE_THEN_CLAUDE, 6, confirmed=0, rejected=4, claude_new=3)
        decision = choose(history)
        assert decision.strategy == s.CLAUDE_ONLY
        assert "precision 0%" in decision.reason

    def test_useful_first_pass_is_kept(self):
        history = runs(s.AZURE_THEN_CLAUDE, 6, confirmed=2, rejected=1, claude_new=2)
        assert choose(history).strategy == s.AZURE_THEN_CLAUDE

    def test_too_few_runs_keeps_default(self):
        history = runs(s.AZURE_THEN_CLAUDE, 4, confirmed=0, rejected=5)
        assert choose(history).strategy == s.AZURE_THEN_CLAUDE

    def test_ratings_override(self):
        history = runs(s.AZURE_THEN_CLAUDE, 6, confirmed=3, reactions_down=1) + runs(
            s.CLAUDE_ONLY, 3, reactions_up=1
        )
        decision = choose(history)
        assert decision.strategy == s.CLAUDE_ONLY
        assert "rate" in decision.reason

    def test_exploration_flips(self):
        assert choose([], seed="explore").strategy == s.CLAUDE_ONLY

    def test_only_recent_window_counts(self):
        recent = runs(s.AZURE_THEN_CLAUDE, s.WINDOW, confirmed=3, rejected=1)
        old = runs(s.AZURE_THEN_CLAUDE, 40, confirmed=0, rejected=9, claude_new=9)
        assert choose(recent + old).strategy == s.AZURE_THEN_CLAUDE


def test_explore_rate_is_about_right(monkeypatch):
    monkeypatch.undo()
    hits = sum(s._explore(f"seed-{i}") for i in range(2000))
    assert 0.10 < hits / 2000 < 0.20


class TestMetricsMarker:
    def test_round_trip_with_reactions(self):
        metrics = s.RunMetrics(
            strategy=s.CLAUDE_ONLY, confirmed=2, cost_usd=0.12, models={"review": "m"}
        )
        body = "review text\n" + s.metrics_marker(metrics)
        parsed = s.parse_metrics(body, {"+1": 2, "-1": 1})
        assert parsed.confirmed == 2
        assert parsed.models == {"review": "m"}
        assert parsed.rating == 1

    def test_no_marker(self):
        assert s.parse_metrics("just a comment") is None

    def test_bad_json(self):
        assert s.parse_metrics("<!-- sdlc-review-metrics {nope} -->") is None

    def test_unknown_fields_ignored(self):
        marker = '<!-- sdlc-review-metrics {"strategy": "claude_only", "future": 1} -->'
        assert s.parse_metrics(marker).strategy == s.CLAUDE_ONLY


DIFF = (
    "diff --git a/app/a.py b/app/a.py\n+++ b/app/a.py\n+x = 1\n"
    "diff --git a/app/b.py b/app/b.py\n+++ b/app/b.py\n+y = 2\n"
)


class TestDiff:
    def test_split(self):
        assert [p for p, _ in backends.split_diff(DIFF)] == ["app/a.py", "app/b.py"]

    def test_chunks_group_and_truncate(self):
        files = [("small", "a" * 40), ("big", "b" * 400), ("small2", "c" * 40)]
        chunks, truncated = backends._chunks(files, limit=50)
        assert truncated == ["big"]
        assert len(chunks) == 3
        assert "diff cut here" in chunks[0] + chunks[1]


class TestPrompt:
    def test_digest_mode_keeps_only_flagged_files(self):
        first = backends.FirstPass(
            model="azure:x",
            digest=[{"file": "app/a.py", "summary": "s"}],
            candidates=[{"id": "c1", "file": "app/b.py"}],
        )
        prompt, omitted = pr_review.claude_prompt("ctx", DIFF, first, True, BUDGET)
        assert "+y = 2" in prompt
        assert "+x = 1" not in prompt
        assert omitted == ["app/a.py"]

    def test_full_diff_without_digest(self):
        prompt, omitted = pr_review.claude_prompt("ctx", DIFF, None, False, BUDGET)
        assert "+x = 1" in prompt and "+y = 2" in prompt
        assert omitted == []

    def test_render_carries_marker_and_pr(self):
        decision = s.Decision(s.CLAUDE_ONLY, "why")
        metrics = s.RunMetrics(strategy=s.CLAUDE_ONLY, models={"review": "m"})
        body = pr_review.render(7, decision, metrics, "body", [], "main")
        assert "<!-- sdlc-review pr=7 -->" in body
        assert s.parse_metrics(body).strategy == s.CLAUDE_ONLY
