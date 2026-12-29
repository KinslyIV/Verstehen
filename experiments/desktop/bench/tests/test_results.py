"""Statistics, verdicts, contention, incomplete PSS and resuming saved runs."""

import json
from dataclasses import asdict

import pytest

from bench import contention, ladder, processes, report, stats
from bench.compare import complete_pairs, finished, order, require_same_display
from bench.run import Options


def test_percentiles_are_measured_values() -> None:
    values = [float(v) for v in range(1, 101)]
    assert stats.percentile(values, 50) == 50
    assert stats.percentile(values, 95) == 95
    assert stats.percentile([7], 95) == 7


@pytest.mark.parametrize(
    ("pairs", "expected"),
    [
        ([(100, 130), (200, 225), (300, 340)], "differs"),
        ([(100, 130), (200, 225), (300, 290)], "unclear"),
        ([(100, 108), (200, 209), (300, 307)], "no difference seen"),
        ([(100, 130), (200, 225)], "too few pairs"),
    ],
)
def test_the_verdict_comes_from_paired_differences(
    pairs: list[tuple[float, float]], expected: str
) -> None:
    assert stats.paired(pairs, 10)["verdict"] == expected


def saved_run(**changes: object) -> dict:
    run = {
        "variant": "qt",
        "options": asdict(Options()),
        "environment": {"revision": "r", "app_build": "b", "variant_file": "v"},
        "failed": None,
        "contention": {"contended": False},
    }
    return run | changes


def test_each_comparison_uses_only_its_complete_rounds(tmp_path) -> None:
    def write(name: str, **changes: object) -> None:
        (tmp_path / name).mkdir()
        (tmp_path / name / "run.json").write_text(json.dumps(saved_run(**changes)))

    for number in range(4):
        write(f"round-{number}-0-qt")
    write("round-0-1-split-qt")
    write("round-2-1-split-qt", failed="a step")
    write("round-3-1-split-qt")
    write("round-1-2-cef")
    manifest = {
        "variants": ["qt", "split-qt", "cef"],
        "pairs": 3,
        "allow_contended": False,
    }
    assert [n for n, _, _ in complete_pairs(tmp_path, manifest, 1)] == [0]
    assert [n for n, _, _ in complete_pairs(tmp_path, manifest, 2)] == [1]


def test_runs_with_different_steps_are_not_compared() -> None:
    def run(variant: str, timing: str) -> dict:
        return saved_run(variant=variant, timings=[{"name": timing, "ms": 1}])

    pairs = [(0, run("qt", "switch_ms"), run("cef", "pdf_open_ms"))]
    with pytest.raises(SystemExit, match="same steps"):
        report.render_compare(["qt", "cef"], [pairs])


def run_with(unreadable_rss_kib: int) -> dict:
    sample = {
        "t": 1.0,
        "procs": {"1": [1024, 0, 512]},
        "rss": {"1": 512, "2": 0},
        "cpu": {"1": 1.0},
        "machine": {
            "busy": 0,
            "harness": 0,
            "display": 0,
            "load": 1,
            "stalled_us": 0,
        },
        "unreadable": {"2": unreadable_rss_kib},
    }
    return {
        "processes": {
            "1": {"class": "main", "cmd": "app"},
            "2": {"class": "renderer", "cmd": "renderer", "seccomp": 2},
        },
        "samples": [sample],
        "phases": [{"name": "idle", "cycle": 0, "start": 0.0, "end": 2.0}],
    }


def test_the_whole_rss_of_an_unreadable_process_bounds_the_gap() -> None:
    assert stats.pss_usable(run_with(8 * 1024))
    assert not stats.pss_usable(run_with(9 * 1024))


def test_the_phase_table_withholds_pss_when_the_gap_is_large() -> None:
    def footprint(run: dict) -> str:
        return report.phase_table(run).splitlines()[-1].split("|")[3].strip()

    assert footprint(run_with(0)) == "2"
    assert footprint(run_with(200 * 1024)) == "n/a"


def test_terminal_tools_count_only_in_the_all_in_total() -> None:
    run = {
        "processes": {"1": {"class": "main"}, "2": {"class": "terminal"}},
        "samples": [{"t": 1.0, "procs": {"1": [2048, 1024, 512], "2": [1024, 0, 0]}}],
    }
    metrics = ("pss", "footprint", "all-in", "private", "swap")
    assert [stats.totals(run, m)[0][1] for m in metrics] == [2.0, 2.5, 3.5, 1.0, 0.5]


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


def test_resume_skips_only_usable_runs_with_the_same_setup(tmp_path) -> None:
    options = Options()
    expected = {"revision": "r", "app_build": "b", "variant_file": "v"}
    path = tmp_path / "run.json"
    assert not finished(tmp_path, "qt", options, expected)
    path.write_text(json.dumps(saved_run()))
    assert finished(tmp_path, "qt", options, expected)
    for changed in expected:
        with pytest.raises(SystemExit, match=changed):
            finished(tmp_path, "qt", options, expected | {changed: "other"})
    path.write_text(json.dumps(saved_run(contention={"contended": True})))
    assert not finished(tmp_path, "qt", options, expected)
    assert finished(tmp_path, "qt", options, expected, allow_contended=True)
    path.write_text(json.dumps(saved_run(failed="the machine was suspended")))
    assert not finished(tmp_path, "qt", options, expected, allow_contended=True)


def test_a_run_on_another_screen_is_refused_and_not_counted(tmp_path) -> None:
    run = saved_run(environment={"scale": 2, "window_system": "wayland"})
    require_same_display(run, (2, "wayland"), tmp_path)
    with pytest.raises(SystemExit):
        require_same_display(run, (1, "wayland"), tmp_path)
    assert json.loads((tmp_path / "run.json").read_text())["failed"]


def test_a_ladder_step_from_another_setup_is_not_mixed_in(tmp_path) -> None:
    path = tmp_path / "python-0.json"
    assert not ladder.finished(path, "abc", 10)
    path.write_text(json.dumps({"revision": "abc", "settle": 10}))
    assert ladder.finished(path, "abc", 10)
    with pytest.raises(SystemExit):
        ladder.finished(path, "other revision", 10)
    with pytest.raises(SystemExit):
        ladder.finished(path, "abc", 4)


def test_the_launch_order_rotates_each_round() -> None:
    assert [order(2, i) for i in range(3)] == [[0, 1], [1, 0], [0, 1]]
    assert [order(3, i) for i in range(3)] == [[0, 1, 2], [1, 2, 0], [2, 0, 1]]


def test_the_open_ended_typing_phase_stays_out_of_the_overall_figures() -> None:
    events = [{"phase": "switch", "ms": 10}, {"phase": "backend-pdf", "ms": 900}]
    assert stats.comparable(events) == events[:1]


def test_a_provider_and_its_reparented_helpers_are_their_own_class() -> None:
    cmdlines = {
        10: ["python", "-m", "verstehen.desktop"],
        11: ["/usr/bin/codex", "app-server"],
        12: ["node", "/opt/mcp-helper.js"],
    }
    born, now = {10: 1, 11: 10, 12: 11}, {10: 1, 11: 10, 12: 1}
    classes = processes.classify(cmdlines, now, {}, 10, born)
    assert classes == {10: "main", 11: "provider", 12: "provider"}


def test_the_study_compares_each_step_with_the_same_action_done_alone() -> None:
    def phase(name: str, start: float) -> dict:
        return {"name": name, "cycle": 0, "start": start, "end": start + 1}

    def timing(step: str, ms: float) -> dict:
        return {"phase": step, "cycle": 0, "name": "note_save_ms", "ms": ms}

    run = {
        "processes": {},
        "samples": [],
        "options": {"study": True},
        "phases": [phase("alone-note", 0), phase("study-job+note", 1)],
        "timings": [timing("alone-note", 800), timing("study-job+note", 1600)],
    }
    values = stats.study_values(run)
    assert values["alone-note", "note_save_ms"] == 800
    assert values["study-job+note", "note_save_ms"] == 1600
    assert "alone-note" in stats.STUDY_BASELINES["study-job+note"]
