import json
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from verstehen.store.entries import (
    ENTRY,
    AssistantEntry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.evidence_query import MAX_RESULT_BYTES, EvidenceStopped
from verstehen.store.session_evidence import SavedSessionRecord
from verstehen.store.sessions import Session, SessionKind
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread
from verstehen.teaching.practice.state import (
    concluded_by_dismissal_pair,
    new_problem_dismissed_marker,
    new_thinking_message,
)
from verstehen.teaching.session_evidence.grep import GrepInput, grep_evidence
from verstehen.teaching.session_evidence.projection import (
    EvidenceEvent,
    SavedEvidence,
    SourcePosition,
    project_session,
)
from verstehen.teaching.session_evidence.query import query_evidence as run_query

AT = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


def query_evidence(*args) -> Any:
    return run_query(*args)


def never() -> bool:
    return False


def record(
    entries,
    *,
    kind: SessionKind = "teach",
    threads=(),
    session_id="s1",
    title="Calculus",
):
    return SavedSessionRecord(
        Session(id=session_id, title=title, kind=kind, created_at=AT, updated_at=AT),
        [ENTRY.dump_json(entry).decode() for entry in entries],
        list(threads),
    )


def call(name: str, call_id: str, arguments: dict, **fields) -> AssistantEntry:
    return AssistantEntry(
        parts=[ToolCallPart(tool_call_id=call_id, tool_name=name, arguments=arguments)],
        **fields,
    )


def quiz_answer(**fields) -> dict:
    return {
        "kind": "quiz",
        "question_text": "Which rule?",
        "dont_know": False,
        "answers": [{"index": 2, "label": "Chain rule", "value": "chain"}],
        "option_order": {"A": 1, "B": 0},
        "answered_at": "2026-12-01T09:31:00.000Z",
        **fields,
    }


QUIZ = {
    "question": "Which rule?",
    "options": [{"label": "Product rule"}, {"label": "Chain rule", "value": "chain"}],
    "explanation": "Composition needs the chain rule.",
    "correctAnswer": "chain",
    "details": "Think about f(g(x)).",
    "type": "check",
    "nodeId": "chain",
}


def teaching_entries():
    return [
        UserEntry(text="Teach me derivatives"),
        AssistantEntry(
            parts=[
                TextPart(text="Let's start."),
                ToolCallPart(tool_call_id="q1", tool_name="quiz", arguments=QUIZ),
            ]
        ),
        ToolResultEntry(
            tool_call_id="q1",
            tool_name="quiz",
            text="{}",
            details=quiz_answer(
                correct=True, confidence=3, thinking="Outer then inner"
            ),
        ),
        call("send_to_user", "s1", {"message": "Right, the chain rule."}),
        ToolResultEntry(tool_call_id="s1", tool_name="send_to_user", text="ok"),
    ]


def test_projection_keeps_learner_tutor_question_and_answer_evidence():
    evidence = project_session(record(teaching_entries()))
    assert evidence is not None
    kinds = [
        (e.kind, e.position.message_index, e.position.part_index)
        for e in evidence.events
    ]
    assert kinds == [
        ("learner_text", 0, 0),
        ("tutor_text", 1, 0),
        ("question", 1, 1),
        ("answer", 2, 0),
        ("tutor_text", 3, 0),
    ]
    question, answer = evidence.events[2], evidence.events[3]
    assert question.text == "Which rule?"
    assert question.context == "Think about f(g(x))."
    assert (question.node_id, question.question_type) == ("chain", "check")
    assert question.options == [{"label": "Product rule"}, {"label": "Chain rule"}]
    assert answer.pose == question.position
    assert answer.choices == [{"label": "Chain rule", "index": 2, "letter": "B"}]
    assert (answer.correct, answer.confidence, answer.thinking) == (
        True,
        3,
        "Outer then inner",
    )
    assert answer.reveal_text == "Composition needs the chain rule."
    assert evidence.events[4].tool == "send_to_user"
    assert evidence.created_at == "2026-12-01T09:30:00.000Z"


def test_projection_skips_failed_calls_and_records_dismissals_without_grades():
    entries = [
        call("quiz", "q1", QUIZ, stop_reason="aborted"),
        call("quiz", "q2", QUIZ),
        ToolResultEntry(
            tool_call_id="q2",
            tool_name="quiz",
            text="{}",
            details=quiz_answer(dismissed=True, correct=False),
        ),
        call("send_to_user", "s1", {"message": "Not delivered"}),
        ToolResultEntry(
            tool_call_id="s1", tool_name="send_to_user", text="no", is_error=True
        ),
    ]
    evidence = project_session(record(entries))
    assert evidence is not None
    assert [e.kind for e in evidence.events] == ["question", "answer"]
    assert evidence.events[1].dismissed is True
    assert evidence.events[1].correct is None


def test_projection_links_practice_work_and_outcomes_to_their_problem():
    problem = {
        "statement": "Differentiate sin(x^2).",
        "mode": "recall",
        "modelSolution": "2x cos(x^2)",
    }
    conclude = {"outcome": "solvedWithHints", "verdict": "Good", "rung": "R1"}
    dismissed_call, dismissed_ack = concluded_by_dismissal_pair("p2")
    entries = [
        call("problem", "p1", problem),
        ToolResultEntry(tool_call_id="p1", tool_name="problem", text="posed"),
        new_thinking_message("p1", "Chain rule: cos(x^2) times 2x"),
        call("conclude", "c1", conclude),
        ToolResultEntry(tool_call_id="c1", tool_name="conclude", text="done"),
        call("problem", "p2", problem),
        ToolResultEntry(tool_call_id="p2", tool_name="problem", text="posed"),
        new_problem_dismissed_marker("p2"),
        dismissed_call,
        dismissed_ack,
    ]
    evidence = project_session(record(entries, kind="practice"))
    assert evidence is not None
    rows = evidence.events
    assert [row.kind for row in rows] == [
        "problem",
        "work",
        "outcome",
        "problem",
        "outcome",
    ]
    assert rows[1].pose == rows[0].position
    assert (rows[2].outcome, rows[2].rung, rows[2].reveal_text) == (
        "solvedWithHints",
        "R1",
        "2x cos(x^2)",
    )
    assert rows[2].pose == rows[0].position
    assert (rows[4].outcome, rows[4].dismissed, rows[4].pose) == (
        "dismissed",
        True,
        rows[3].position,
    )


def test_projection_keeps_history_before_a_compaction_and_original_side_exchanges():
    thread = SideThread(
        id="t1",
        anchor=SideAnchor(entry_id="a1", block_text="Let's start."),
        messages=[
            SideExchange(role="user", text="Why the chain rule?"),
            SideExchange(role="assistant", text="Because it is a composition."),
        ],
    )
    entries = [
        *teaching_entries(),
        MarkerEntry(marker_type="compaction", content="Summary of the lesson"),
        UserEntry(text="Continue"),
    ]
    evidence = project_session(record(entries, threads=[thread]))
    assert evidence is not None
    assert evidence.events[0].text == "Teach me derivatives"
    assert evidence.events[-1].text == "Continue"
    assert all("Summary" not in (e.text or "") for e in evidence.events)
    assert [
        (m.role, m.message_index, m.anchor_message_id) for m in evidence.side_messages
    ] == [
        ("user", 0, "a1"),
        ("assistant", 1, "a1"),
    ]


def test_projection_skips_a_session_with_an_unreadable_entry_or_another_kind():
    broken = record(teaching_entries())
    broken.payloads.append('{"kind": "assistant", "parts": 3}')
    assert project_session(broken) is None
    assert project_session(record(teaching_entries(), kind="chat")) is None
    assert project_session(record(teaching_entries(), kind="code")) is None


def evidence_with(*texts: str, session_id="s1", title="Calculus") -> SavedEvidence:
    return SavedEvidence(
        session_id,
        title,
        "teach",
        "2026-12-01T09:30:00.000Z",
        "2026-12-01T09:30:00.000Z",
        [
            EvidenceEvent(SourcePosition(f"e{i}", i, 0, 1), "learner_text", text=text)
            for i, text in enumerate(texts)
        ],
    )


def test_query_joins_answers_to_their_pose_and_reports_coverage():
    evidence = project_session(record(teaching_entries()))
    result = query_evidence(
        "SELECT q.text, a.choices_json FROM events a JOIN events q ON "
        "q.session_id=a.session_id AND q.message_index=a.pose_message_index "
        "AND q.part_index=a.pose_part_index WHERE a.kind='answer'",
        [evidence, None],
        never,
    )
    assert result["columns"] == ["text", "choices_json"]
    assert json.loads(result["rows"][0][1]) == [
        {"label": "Chain rule", "index": 2, "letter": "B"}
    ]
    assert result["rows"][0][0] == "Which rule?"
    assert result["coverage"] == {"sessions": 1, "skipped": 1, "complete": False}


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        (
            "DELETE FROM events",
            "Expected one read-only SQLite SELECT or WITH statement",
        ),
        ("PRAGMA table_info(events)", "Expected one read-only"),
        ("ATTACH ':memory:' AS other", "Expected one read-only"),
        ("SELECT 1; SELECT 2", "Expected just one SQL statement"),
        ("WITH x AS (SELECT 1) DELETE FROM events", "not authorized"),
        ("SELECT * FROM sqlite_schema", "prohibited"),
        ("SELECT * FROM pragma_table_info('events')", "prohibited"),
        ("SELECT load_extension('x')", "not authorized to use function"),
        ("SELECT 1 /* \0 */", "SQL must be text of at most"),
        ("SELECT '" + "x" * 17_000 + "'", "SQL must be text of at most"),
    ],
)
def test_query_refuses_anything_but_one_read_only_select(sql: str, error: str):
    with pytest.raises(ValueError, match=error.replace("(", r"\(")):
        query_evidence(sql, [evidence_with("hi")], never)


def test_query_allows_ctes_recursion_json_tables_and_aggregates():
    result = query_evidence(
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 3) "
        "SELECT (SELECT sum(i) FROM n), (SELECT count(*) FROM json_each('[1,2]')), "
        "(SELECT count(*) FROM events)",
        [evidence_with("a", "b")],
        never,
    )
    assert result["rows"] == [[6, 2, 2]]


def test_query_caps_rows_cells_and_bytes():
    rows = query_evidence(
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 200) "
        "SELECT i FROM n",
        [],
        never,
    )
    assert len(rows["rows"]) == 100 and rows["truncated"]["rows"] is True
    cells = query_evidence(
        "SELECT text FROM events", [evidence_with("é" * 3000)], never
    )
    cell = cells["rows"][0][0]
    assert cells["truncated"]["cells"] is True
    assert len(cell["textPrefix"].encode()) == 2048 and cell["omittedBytes"] == 3952
    large = evidence_with(*("x" * 2000 for _ in range(40)))
    capped = query_evidence("SELECT text FROM events", [large], never)
    assert capped["truncated"]["bytes"] is True
    encoded = json.dumps(capped, ensure_ascii=False, separators=(",", ":")).encode()
    assert len(encoded) <= MAX_RESULT_BYTES


def test_query_stops_at_the_deadline():
    deadline = time.monotonic() + 0.2
    with pytest.raises(EvidenceStopped):
        query_evidence(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
            "SELECT count(*) FROM n",
            [evidence_with("a")],
            lambda: time.monotonic() > deadline,
        )


def grep(*sessions, **input) -> dict:
    return grep_evidence(GrepInput(**input), sessions, never)


def test_grep_reports_exact_coordinates_and_one_match_per_field():
    hits = grep(
        evidence_with("no", "the chain rule and the chain rule"), pattern="chain"
    )
    assert hits["hits"] == [
        {
            "table": "events",
            "session_id": "s1",
            "message_index": 1,
            "part_index": 0,
            "kind": "learner_text",
            "field": "text",
            "title": "Calculus",
            "snippet": "the chain rule and the chain rule",
            "offset": 5,
        }
    ]
    assert hits["coverage"] == {
        "sessions": 1,
        "skipped": 0,
        "complete": True,
        "scanFinished": True,
    }


def test_grep_searches_option_labels_side_messages_and_respects_case_and_literal():
    evidence = project_session(
        record(
            teaching_entries(),
            threads=[
                SideThread(
                    id="t1",
                    anchor=SideAnchor(entry_id="a1"),
                    messages=[SideExchange(role="user", text="What about (x+1)?")],
                )
            ],
        )
    )
    options = grep(evidence, pattern="^CHAIN RULE$", ignore_case=True)
    assert [(h["field"], h.get("entry_index")) for h in options["hits"]] == [
        ("options_json", 1),
        ("choices_json", 0),
    ]
    assert grep(evidence, pattern="^CHAIN RULE$")["hits"] == []
    side = grep(evidence, pattern="(x+1)", literal=True)
    assert [(h["table"], h["thread_id"], h["offset"]) for h in side["hits"]] == [
        ("side_messages", "t1", 12)
    ]


def test_grep_adds_neighboring_rows_as_context_and_marks_clipped_excerpts():
    hits = grep(
        evidence_with("before", "target here", "y" * 600), pattern="target", context=1
    )
    (hit,) = hits["hits"]
    assert [(row["relative"], row["snippet"][:6]) for row in hit["context"]] == [
        (-1, "before"),
        (1, "yyyyyy"),
    ]
    assert len(hit["context"][1]["snippet"]) == 500
    assert hits["truncated"]["excerpts"] is True


def test_grep_stops_at_its_hit_limit_and_scopes_to_ordered_sessions():
    first = evidence_with("chain", "chain", session_id="a")
    second = evidence_with("chain", session_id="b")
    limited = grep(first, second, pattern="chain", limit=1)
    assert [h["session_id"] for h in limited["hits"]] == ["a"]
    assert limited["truncated"]["hits"] is True
    assert limited["coverage"]["scanFinished"] is False
    assert limited["coverage"]["complete"] is False


def test_grep_keeps_output_within_its_byte_cap():
    evidence = evidence_with(*("chain " + "z" * 600 for _ in range(100)))
    result = grep(evidence, pattern="chain", limit=100)
    assert result["truncated"]["bytes"] is True
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    assert len(encoded) <= MAX_RESULT_BYTES


def test_grep_reports_a_byte_offset_when_a_nul_precedes_the_match():
    (hit,) = grep(evidence_with("é\0chain"), pattern="chain")["hits"]
    assert (hit["offset"], hit["byte_offset"]) == (3, 4)


@pytest.mark.parametrize(
    ("input", "error"),
    [
        ({"pattern": "("}, "not a valid regular expression"),
        ({"pattern": "x" * 2049}, "1–2048 UTF-8 bytes"),
        ({"pattern": "x", "limit": 101}, "limit must be 1–100"),
        ({"pattern": "x", "context": 3}, "context must be 0–2"),
    ],
)
def test_grep_refuses_invalid_input(input: dict, error: str):
    with pytest.raises(ValueError, match=error):
        grep(evidence_with("x"), **input)


def test_grep_stops_when_a_regex_outlives_the_deadline():
    with pytest.raises(EvidenceStopped):
        grep_evidence(
            GrepInput(pattern="(a|aa)+$"),
            [evidence_with("a" * 40 + "!")],
            never,
            time.monotonic() + 0.2,
        )
