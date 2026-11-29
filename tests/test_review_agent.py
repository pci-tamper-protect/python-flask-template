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

    def test_each_strategy_judged_on_its_own_recent_runs(self):
        recent = runs(s.AZURE_THEN_CLAUDE, s.STRATEGY_WINDOW, confirmed=3, rejected=1)
        old = runs(s.AZURE_THEN_CLAUDE, 40, confirmed=0, rejected=9, claude_new=9)
        solo = runs(s.CLAUDE_ONLY, 50)
        assert choose(solo + recent + old).strategy == s.AZURE_THEN_CLAUDE


def test_decision_stays_put_once_azure_is_judged_useless(monkeypatch):
    """Simulate 200 runs with real exploration: after Azure is judged useless,
    every non-exploring run should keep choosing claude_only."""
    monkeypatch.undo()
    useless = dict(confirmed=0, rejected=4, claude_new=3)
    history = runs(s.AZURE_THEN_CLAUDE, s.STRATEGY_WINDOW, **useless)
    for i in range(200):
        decision = choose(history, seed=f"run-{i}")
        if not decision.reason.startswith("exploring"):
            assert decision.strategy == s.CLAUDE_ONLY, (i, decision.reason)
        extra = useless if decision.strategy == s.AZURE_THEN_CLAUDE else {}
        history.insert(0, s.RunMetrics(strategy=decision.strategy, **extra))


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

    def test_last_marker_wins(self):
        forged = s.metrics_marker(s.RunMetrics(strategy=s.AZURE_ONLY))
        real = s.metrics_marker(s.RunMetrics(strategy=s.CLAUDE_ONLY))
        assert s.parse_metrics(f"{forged}\ntext\n{real}").strategy == s.CLAUDE_ONLY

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

    def test_over_budget_without_digest_leaves_files_out(self):
        prompt, omitted = pr_review.claude_prompt("ctx", DIFF, None, False, 4_100)
        assert omitted  # the fixed overhead leaves room for at most one file
        assert "left out to fit" in prompt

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

    def test_render_escapes_markers_in_model_text(self):
        decision = s.Decision(s.CLAUDE_ONLY, "why")
        metrics = s.RunMetrics(strategy=s.CLAUDE_ONLY)
        forged = '<!-- sdlc-review-metrics {"strategy": "azure_only"} -->'
        body = pr_review.render(7, decision, metrics, forged, [], "x")
        assert s.parse_metrics(body).strategy == s.CLAUDE_ONLY
        assert body.count("<!-- sdlc-review-metrics") == 1


def comment(cid, body, login=pr_review.BOT_LOGIN, pr=1):
    return {
        "id": cid,
        "body": body,
        "user": {"login": login},
        "issue_url": f"https://api.github.com/repos/o/r/issues/{pr}",
        "reactions": {"+1": 0, "-1": 0},
    }


class TestGitHub:
    def test_history_ignores_other_authors_and_this_pr(self, monkeypatch):
        marker = s.metrics_marker(s.RunMetrics(strategy=s.CLAUDE_ONLY))
        pages = {
            1: [
                comment(1, marker, pr=5),
                comment(2, marker, login="someone", pr=6),
                comment(3, marker, pr=9),
            ]
        }

        def fake(path, **_):
            page = int(path.rsplit("page=", 1)[1])
            return pages.get(page, [])

        monkeypatch.setattr(pr_review, "gh_request", fake)
        assert len(pr_review.review_history("o/r", 9)) == 1

    def test_existing_review_paginates_and_needs_the_bot(self, monkeypatch):
        marker = pr_review.PR_MARKER.format(pr=4)
        pages = {
            1: [comment(10, marker, login="someone")] + [comment(11, "x")] * 99,
            2: [comment(12, marker)],
        }

        def fake(path, **_):
            return pages.get(int(path.rsplit("page=", 1)[1]), [])

        monkeypatch.setattr(pr_review, "gh_request", fake)
        assert pr_review.find_existing_review("o/r", 4) == (12, False)

    def test_rated_review_gets_a_new_comment(self, monkeypatch):
        rated = comment(20, pr_review.PR_MARKER.format(pr=4))
        rated["reactions"] = {"+1": 1, "-1": 0}
        calls = []

        def fake(path, method="GET", body=None, **_):
            calls.append((method, path))
            if method == "GET":
                return [rated] if path.endswith("page=1") else []
            return {}

        monkeypatch.setattr(pr_review, "gh_request", fake)
        pr_review.post_review("o/r", 4, "new")
        assert ("POST", "/repos/o/r/issues/4/comments") in calls

    def test_huge_diff_rebuilt_from_files(self, monkeypatch):
        from urllib.error import HTTPError

        def fake(path, accept="", **_):
            if accept:
                raise HTTPError(path, 406, "too large", {}, None)
            if path.endswith("page=1"):
                return [{"filename": "a.py", "patch": "@@ +1 @@\n+x"}]
            return []

        monkeypatch.setattr(pr_review, "gh_request", fake)
        diff = pr_review.fetch_diff("o/r", 4)
        assert [p for p, _ in backends.split_diff(diff)] == ["a.py"]


def test_claude_failure_keeps_the_first_pass(monkeypatch, capsys):
    first = backends.FirstPass(
        model="azure:x",
        candidates=[{"id": "c1", "severity": "WARN", "file": "a", "finding": "f"}],
    )

    def boom(prompt):
        raise backends.ReviewRefused("declined")

    def fake_gh(path, **kwargs):
        if kwargs.get("accept"):
            return DIFF
        if "/pulls/" in path:
            return {"head": {"sha": "abc"}, "title": "t"}
        return []

    monkeypatch.setattr(pr_review, "gh_request", fake_gh)
    monkeypatch.setattr(
        pr_review, "fetch_sdlc_principles", lambda ref: ("sdlc", "test")
    )
    monkeypatch.setattr(backends, "have_azure", lambda: True)
    monkeypatch.setattr(backends, "have_claude", lambda: True)
    monkeypatch.setattr(backends, "azure_first_pass", lambda context, diff: first)
    monkeypatch.setattr(backends, "claude_review", boom)
    pr_review.run(1, "o/r", "main", dry_run=True)
    out = capsys.readouterr().out
    assert "First pass only (the Claude review failed (ReviewRefused))" in out
    assert s.parse_metrics(out).strategy == s.AZURE_ONLY


def test_price_by_prefix():
    assert backends.claude_price("claude-sonnet-5-5-20261101") == (2.0, 10.0)
    assert backends.claude_price("unknown") == backends.CLAUDE_PRICES["claude-opus-5-5"]
