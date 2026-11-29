"""Tests for the PR review agent's strategy and plumbing (no model calls)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agents"))

import pr_review  # noqa: E402
import review_backends as backends  # noqa: E402
import review_strategy as s  # noqa: E402

BUDGET = 150_000


def escalate(
    score, claude=True, seed="s", threshold=1.0, explore_percent=0.0, tokens=1_000
):
    return s.escalation(
        score,
        have_claude=claude,
        threshold=threshold,
        explore_percent=explore_percent,
        seed=seed,
        diff_tokens=tokens,
        claude_budget_tokens=BUDGET,
    )


def cand(severity, file="app/x.py"):
    return {"severity": severity, "file": file}


class TestValueScore:
    def test_weights(self):
        assert s.value_score([cand("CRITICAL")]) == 1.0
        assert s.value_score([cand("WARN"), cand("INFO")]) == 0.4

    def test_sensitive_paths_weigh_more(self):
        assert s.value_score([cand("WARN", ".github/workflows/ci.yml")]) == 0.525
        assert s.value_score([cand("WARN", "app/auth.py")]) == 0.525

    def test_unknown_severity_is_minor(self):
        assert s.value_score([cand("weird")]) == 0.05

    def test_empty(self):
        assert s.value_score([]) == 0.0


class TestInitial:
    def args(self, azure, claude):
        return dict(
            have_azure=azure,
            have_claude=claude,
            diff_tokens=1,
            claude_budget_tokens=BUDGET,
        )

    def test_azure_first_whenever_available(self):
        assert s.initial_strategy(**self.args(True, True)).strategy == s.AZURE_ONLY

    def test_claude_only_without_azure(self):
        assert s.initial_strategy(**self.args(False, True)).strategy == s.CLAUDE_ONLY

    def test_skip_without_credentials(self):
        assert s.initial_strategy(**self.args(False, False)).strategy == s.SKIP


class TestEscalation:
    def test_high_value_escalates(self):
        decision = escalate(1.2)
        assert decision.strategy == s.AZURE_THEN_CLAUDE
        assert not decision.explored

    def test_low_value_stays_on_azure(self):
        assert escalate(0.4).strategy == s.AZURE_ONLY

    def test_exploration_escalates_below_threshold(self):
        decision = escalate(0.4, explore_percent=100)
        assert decision.strategy == s.AZURE_THEN_CLAUDE
        assert decision.explored

    def test_no_claude_never_escalates(self):
        assert escalate(5.0, claude=False).strategy == s.AZURE_ONLY

    def test_large_diff_escalates_in_digest_mode(self):
        assert escalate(2.0, tokens=BUDGET + 1).digest_mode

    def test_settings_from_env(self, monkeypatch):
        monkeypatch.setenv("REVIEW_ESCALATE_THRESHOLD", "2.5")
        monkeypatch.setenv("REVIEW_EXPLORE_PERCENT", "")
        assert s.escalation_settings() == (2.5, s.DEFAULT_EXPLORE_PERCENT)

    def test_explore_rate_is_about_right(self):
        hits = sum(s.explore(f"seed-{i}", 10) for i in range(5000))
        assert 0.08 < hits / 5000 < 0.12


class TestValue:
    def test_claude_value_and_high_value(self):
        m = s.RunMetrics(strategy=s.AZURE_THEN_CLAUDE, escalated=True, new_critical=1)
        assert m.claude_value == 3.0 and m.high_value
        low = s.RunMetrics(strategy=s.AZURE_THEN_CLAUDE, escalated=True, rejected=3)
        assert round(low.claude_value, 2) == 0.6 and not low.high_value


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
    def test_existing_review_paginates_and_needs_the_bot(self, monkeypatch):
        marker = pr_review.PR_MARKER.format(pr=4)
        pages = {
            1: [comment(10, marker, login="someone")] + [comment(11, "x")] * 99,
            2: [comment(12, marker)],
        }

        def fake(path, **_):
            return pages.get(int(path.rsplit("page=", 1)[1]), [])

        monkeypatch.setattr(pr_review, "gh_request", fake)
        assert pr_review.find_existing_review("o/r", 4)[:2] == (12, False)

    def test_rated_review_is_left_alone(self, monkeypatch):
        rated = comment(20, pr_review.PR_MARKER.format(pr=4))
        rated["reactions"] = {"+1": 1, "-1": 0}

        def fake(path, **_):
            return [rated] if path.endswith("page=1") else []

        monkeypatch.setattr(pr_review, "gh_request", fake)
        assert pr_review.find_existing_review("o/r", 4)[:2] == (20, True)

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
    monkeypatch.setenv("REVIEW_ESCALATE_THRESHOLD", "0")
    pr_review.run(1, "o/r", "main", dry_run=True)
    out = capsys.readouterr().out
    assert "Azure review (the Claude review failed (ReviewRefused))" in out
    metrics = s.parse_metrics(out)
    assert metrics.strategy == s.AZURE_ONLY
    assert metrics.claude_error == "ReviewRefused"


def test_price_by_prefix():
    assert backends.claude_price("claude-sonnet-5-5-20261101") == (2.0, 10.0)
    assert backends.claude_price("unknown") == backends.CLAUDE_PRICES["claude-opus-5-5"]


def test_low_value_pr_never_calls_claude(monkeypatch, capsys):
    first = backends.FirstPass(model="azure:x", candidates=[cand("INFO")])

    def fake_gh(path, **kwargs):
        if kwargs.get("accept"):
            return DIFF
        return {"head": {"sha": "abc"}, "title": "t"} if "/pulls/" in path else []

    def must_not_run(prompt):
        raise AssertionError("Claude called for a low-value PR")

    monkeypatch.setattr(pr_review, "gh_request", fake_gh)
    monkeypatch.setattr(
        pr_review, "fetch_sdlc_principles", lambda ref: ("sdlc", "test")
    )
    monkeypatch.setattr(backends, "have_azure", lambda: True)
    monkeypatch.setattr(backends, "have_claude", lambda: True)
    monkeypatch.setattr(backends, "azure_first_pass", lambda context, diff: first)
    monkeypatch.setattr(backends, "claude_review", must_not_run)
    monkeypatch.setenv("REVIEW_EXPLORE_PERCENT", "0")
    pr_review.run(1, "o/r", "main", dry_run=True)
    metrics = s.parse_metrics(capsys.readouterr().out)
    assert metrics.strategy == s.AZURE_ONLY and not metrics.escalated
    assert metrics.azure_score == 0.05


def test_spend_carries_across_edits(monkeypatch, capsys):
    old = s.RunMetrics(
        strategy=s.AZURE_THEN_CLAUDE, cost_usd=0.3, prior_runs=1, prior_cost_usd=0.2
    )
    existing = comment(
        30, pr_review.PR_MARKER.format(pr=1) + "\n" + s.metrics_marker(old)
    )
    first = backends.FirstPass(model="azure:x", candidates=[])

    def fake_gh(path, **kwargs):
        if kwargs.get("accept"):
            return DIFF
        if "/issues/1/comments" in path:
            return [existing] if path.endswith("page=1") else []
        return {"head": {"sha": "abc"}, "title": "t"} if "/pulls/" in path else []

    monkeypatch.setattr(pr_review, "gh_request", fake_gh)
    monkeypatch.setattr(
        pr_review, "fetch_sdlc_principles", lambda ref: ("sdlc", "test")
    )
    monkeypatch.setattr(backends, "have_azure", lambda: True)
    monkeypatch.setattr(backends, "have_claude", lambda: False)
    monkeypatch.setattr(backends, "azure_first_pass", lambda context, diff: first)
    pr_review.run(1, "o/r", "main", dry_run=True)
    metrics = s.parse_metrics(capsys.readouterr().out)
    assert metrics.prior_runs == 2
    assert metrics.prior_cost_usd == 0.5
