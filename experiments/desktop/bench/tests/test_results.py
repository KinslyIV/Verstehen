"""Statistics, verdicts, contention, incomplete PSS and resuming saved runs."""

import json
from dataclasses import asdict

import pytest

from bench import contention, ladder, stats
from bench.compare import finished, order
from bench.run import Options


def test_percentiles_are_measured_values() -> None:
    values = [float(v) for v in range(1, 101)]
    assert stats.percentile(values, 50) == 50
    assert stats.percentile(values, 95) == 95
    assert stats.percentile([7], 95) == 7


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ([10, 11, 12], [20, 21, 22], "differs"),
        ([10, 12, 14], [11, 12, 13], "within noise"),
        ([10, 11, 12], [11.8, 13, 14], "unclear"),
        ([5, 5, 5], [5, 5, 5], "within noise"),
        ([5, 5, 5], [6, 6, 6], "differs"),
        ([10, 11], [20, 21], "too few runs"),
    ],
)
def test_verdict(a: list[float], b: list[float], expected: str) -> None:
    assert stats.verdict(a, b) == expected


def run_with(unreadable_kib: int) -> dict:
    sample: dict = {
        "t": 1.0,
        "procs": {"1": [1024, 0, 0]},
        "rss": {"1": 512, "2": unreadable_kib},
    }
    sample["unreadable"] = ["2"]
    return {
        "processes": {"1": {"class": "main"}, "2": {"class": "renderer"}},
        "samples": [sample],
    }


def test_pss_is_withheld_when_a_large_process_is_unreadable() -> None:
    assert stats.pss_usable(run_with(2 * 1024))
    assert not stats.pss_usable(run_with(200 * 1024))


def test_an_unreadable_process_still_counts_in_the_fallback_metric() -> None:
    assert stats.totals(run_with(200 * 1024), "rss") == [(1.0, 200.5)]


def test_terminal_tools_count_only_in_the_all_in_total() -> None:
    run = {
        "processes": {"1": {"class": "main"}, "2": {"class": "terminal"}},
        "samples": [{"t": 1.0, "procs": {"1": [2048, 1024, 512], "2": [1024, 0, 0]}}],
    }
    assert [stats.totals(run, m) for m in ("pss", "all", "private", "swap")] == [
        [(1.0, 2.0)],
        [(1.0, 3.0)],
        [(1.0, 1.0)],
        [(1.0, 0.5)],
    ]


def samples(busy_per_second: float) -> list[dict]:
    """Ten seconds in which the app uses one core and `busy_per_second` cores are busy."""
    return [
        {
            "t": float(t),
            "cpu": {"1": float(t)},
            "machine": {
                "busy": busy_per_second * t,
                "harness": 0,
                "display": 0,
                "load": 1,
                "stalled_us": 0,
            },
        }
        for t in range(11)
    ]


def test_only_cpu_used_outside_the_run_counts_as_contention() -> None:
    assert not contention.assess(0, samples(1.0), [])["contended"]
    found = contention.assess(0, samples(3.0), [])
    assert found["contended"] and found["other_cores_mean"] == 2.0
    assert contention.assess(1.5, samples(1.0), [])["contended"]


def test_only_usable_runs_with_the_same_setup_are_skipped_on_resume(tmp_path) -> None:
    options = Options()
    run = {
        "variant": "qt",
        "options": asdict(options),
        "environment": {"revision": "abc"},
        "failed": None,
        "contention": {"contended": False},
    }
    path = tmp_path / "run.json"
    assert not finished(tmp_path, "qt", options, "abc")
    path.write_text(json.dumps(run))
    assert finished(tmp_path, "qt", options, "abc")
    with pytest.raises(SystemExit):
        finished(tmp_path, "qt", options, "other revision")
    path.write_text(json.dumps(run | {"contention": {"contended": True}}))
    assert not finished(tmp_path, "qt", options, "abc")
    assert finished(tmp_path, "qt", options, "abc", allow_contended=True)
    path.write_text(json.dumps(run | {"failed": "the machine was suspended"}))
    assert not finished(tmp_path, "qt", options, "abc", allow_contended=True)


def test_a_ladder_step_from_another_setup_is_not_mixed_in(tmp_path) -> None:
    path = tmp_path / "python-0.json"
    assert not ladder.finished(path, "abc", 10)
    path.write_text(json.dumps({"revision": "abc", "settle": 10}))
    assert ladder.finished(path, "abc", 10)
    with pytest.raises(SystemExit):
        ladder.finished(path, "other revision", 10)
    with pytest.raises(SystemExit):
        ladder.finished(path, "abc", 4)


def test_pairs_alternate_order() -> None:
    assert [order(i) for i in range(3)] == [("a", "b"), ("b", "a"), ("a", "b")]
