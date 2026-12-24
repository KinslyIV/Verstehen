from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.teaching.practice.ledger import (
    fold_practice_ledger,
    format_practice_ledger_for_prompt,
)
from verstehen.teaching.practice.state import (
    new_thinking_message,
)


def _graph_context(*propositions: tuple[str, str, str]) -> MarkerEntry:
    return MarkerEntry(
        marker_type="graph-context",
        content="[Session context]",
        details={
            "propositions": [
                {"id": pid, "name": name, "statement": stmt}
                for pid, name, stmt in propositions
            ]
        },
    )


def _pose(
    call_id: str,
    statement: str,
    *,
    mode: str = "recall",
    target: list[str] | None = None,
    topic: str | None = None,
    error: bool = False,
) -> list[Entry]:
    args: dict[str, object] = {
        "statement": statement,
        "mode": mode,
        "modelSolution": "Solution",
    }
    if target is not None:
        args["target"] = target
    if topic is not None:
        args["topic"] = topic
    return [
        AssistantEntry(
            parts=[
                ToolCallPart(tool_call_id=call_id, tool_name="problem", arguments=args)
            ]
        ),
        ToolResultEntry(
            tool_call_id=call_id,
            tool_name="problem",
            text="ok",
            is_error=error,
        ),
    ]


def _conclude(
    call_id: str,
    outcome: str,
    *,
    rung: str | None = None,
    miss_class: str | None = None,
    retest: bool = False,
    error: bool = False,
) -> list[Entry]:
    return [
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_call_id=call_id,
                    tool_name="conclude",
                    arguments={
                        "outcome": outcome,
                        "verdict": f"Verdict: {outcome}",
                        "rung": rung,
                        "missClass": miss_class,
                        "retest": retest,
                    },
                )
            ]
        ),
        ToolResultEntry(
            tool_call_id=call_id,
            tool_name="conclude",
            text="ok",
            is_error=error,
        ),
    ]


def test_ledger_folds_outcomes_targets_and_retest_queue():
    entries: list[Entry] = [
        _graph_context(
            ("n_power", "Power rule", "d/dx x^n = n x^(n-1)"),
            ("n_chain", "Chain rule", "d/dx f(g(x)) = f'(g(x))g'(x)"),
        ),
        *_pose("p1", "Differentiate x^3", mode="recall", target=["n_power"]),
        *_conclude("c1", "solvedWithHints", rung="R2", retest=True),
        *_pose("p2", "Differentiate sin(x^2)", mode="composition", target=["n_chain"]),
        *_conclude(
            "c2", "surrendered", rung="R4", miss_class="structural", retest=True
        ),
        # Clean retest solve clears n_power from retest queue
        *_pose("p3", "Differentiate x^5", mode="discrimination", target=["n_power"]),
        *_conclude("c3", "solved"),
    ]
    ledger = fold_practice_ledger(entries)
    assert ledger.problems_attempted == 3
    assert ledger.problems_solved == 1
    assert ledger.problems_with_hints == 1
    assert ledger.problems_revealed == 1
    assert ledger.problems_voided == 0
    assert ledger.active_problem is None

    power, chain = ledger.targets
    assert power.status == "solid"
    assert power.attempts == 2
    assert power.modes_tested == ["recall", "discrimination"]
    assert power.highest_rung == "R2"
    assert power.needs_retest is False

    assert chain.status == "missed"
    assert chain.attempts == 1
    assert chain.highest_rung == "R4"
    assert chain.needs_retest is True

    assert len(ledger.retest_queue) == 1
    assert ledger.retest_queue[0].targets == ["n_chain"]
    assert ledger.retest_queue[0].target_names == ["Chain rule"]


def test_ledger_excludes_voided_from_attempts_and_retest_queue():
    entries: list[Entry] = [
        _graph_context(("n_power", "Power rule", "d/dx x^n")),
        *_pose("p1", "Hard integral", target=["n_power"]),
        *_conclude("c1", "voided", retest=False),
        *_pose("p2", "Differentiate x^2", target=["n_power"]),
        *_conclude("c2", "solved"),
    ]
    ledger = fold_practice_ledger(entries)
    assert ledger.problems_attempted == 1
    assert ledger.problems_solved == 1
    assert ledger.problems_voided == 1
    assert ledger.retest_queue == []
    assert ledger.targets[0].attempts == 1
    assert ledger.targets[0].status == "solid"


def test_ledger_tracks_active_counters_ignoring_ask():
    entries: list[Entry] = [
        *_pose("p1", "Compute 2+2", topic="Arithmetic"),
        new_thinking_message("p1", "Do you mean base 10?", action="ask"),
        new_thinking_message("p1", "", action="hint"),
        new_thinking_message("p1", "Maybe 5?", action="submit"),
        new_thinking_message("p1", "", action="flag-bad"),
    ]
    ledger = fold_practice_ledger(entries)
    assert ledger.active_problem is not None
    assert ledger.active_problem.tool_call_id == "p1"
    assert ledger.active_problem.attempts == 1
    assert ledger.active_problem.hints == 1


def test_ledger_retest_queue_matches_free_form_topic_and_survives_compaction():
    entries: list[Entry] = [
        *_pose("p1", "Factor x^2 - 1", topic="Factoring"),
        *_conclude("c1", "movedOn", retest=True),
        MarkerEntry(
            marker_type="compaction",
            content="[SESSION HISTORY COMPACTED] summary omitted details",
            details={"first_kept_entry_id": "kept"},
        ),
    ]
    ledger = fold_practice_ledger(entries)
    assert ledger.problems_attempted == 1
    assert len(ledger.retest_queue) == 1
    assert ledger.retest_queue[0].topic == "Factoring"

    prompt = format_practice_ledger_for_prompt(ledger)
    assert "Live practice state" in prompt
    assert "1 attempted" in prompt
    assert "1 retest(s) pending" in prompt
    assert "Factoring: Factor x^2 - 1" in prompt

    cleared = fold_practice_ledger(
        [
            *entries,
            *_pose("p2", "Factor x^2 - 9", topic="factoring"),
            *_conclude("c2", "solved"),
        ]
    )
    assert cleared.retest_queue == []
    assert cleared.problems_attempted == 2


def test_dismissed_problem_with_synthetic_conclude_records_missed_target_once():
    from verstehen.teaching.practice.state import (
        concluded_by_dismissal_pair,
        new_problem_dismissed_marker,
    )

    entries: list[Entry] = [
        _graph_context(("n_chain", "Chain rule", "d/dx f(g(x))")),
        *_pose("p1", "Differentiate sin(x^2)", mode="composition", target=["n_chain"]),
        new_problem_dismissed_marker("p1"),
        *concluded_by_dismissal_pair("p1"),
    ]
    ledger = fold_practice_ledger(entries)
    assert ledger.problems_attempted == 1
    assert ledger.problems_revealed == 1
    assert ledger.active_problem is None
    assert ledger.targets[0].status == "missed"
    assert ledger.targets[0].attempts == 1
    assert ledger.targets[0].needs_retest is True
    assert len(ledger.retest_queue) == 1
    assert ledger.retest_queue[0].targets == ["n_chain"]


def test_solving_one_target_keeps_remaining_target_in_retest_queue():
    entries: list[Entry] = [
        _graph_context(
            ("n_a", "Rule A", "A"),
            ("n_b", "Rule B", "B"),
        ),
        *_pose("p1", "Combined A and B", target=["n_a", "n_b"]),
        *_conclude("c1", "surrendered", retest=True),
        *_pose("p2", "Only A", target=["n_a"]),
        *_conclude("c2", "solved"),
    ]
    ledger = fold_practice_ledger(entries)
    assert len(ledger.retest_queue) == 1
    assert ledger.retest_queue[0].targets == ["n_b"]
    assert ledger.retest_queue[0].target_names == ["Rule B"]


def test_needs_retest_flag_tracks_remaining_queue_after_hinted_solve():
    entries: list[Entry] = [
        MarkerEntry(
            marker_type="graph-context",
            content="",
            details={"propositions": [{"id": "n_a", "name": "Rule A"}]},
        ),
        *_pose("p1", "Problem 1 on A", target=["n_a"]),
        *_conclude("c1", "surrendered", retest=True),
        *_pose("p2", "Problem 2 on A", target=["n_a"]),
        *_conclude("c2", "solvedWithHints", rung="R2", retest=False),
    ]
    ledger = fold_practice_ledger(entries)
    assert len(ledger.retest_queue) == 1
    assert ledger.targets[0].needs_retest is True
