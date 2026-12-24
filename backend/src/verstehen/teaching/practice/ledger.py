from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from pydantic import JsonValue

from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.teaching.practice.schemas import (
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
    ProblemMode,
    Rung,
)
from verstehen.teaching.practice.state import thinking_action
from verstehen.teaching.questions.validation import parse_json

TargetStatus = Literal["untested", "solid", "shaky", "missed"]
RUNG_RANK: dict[str, int] = {
    "R0": 0,
    "R1": 1,
    "R2": 2,
    "R3": 3,
    "R4": 4,
    "R5": 5,
}
MODE_ABBR: dict[str, str] = {
    "recall": "R",
    "discrimination": "D",
    "composition": "C",
}

PRACTICE_V2_ADDENDUM = """

---

## Practice actions, voided problems, and wrap-up

Learner messages during an active problem may start with an action tag:
- `[CLARIFYING QUESTION]` — answer the question about wording or scope without hinting or grading; do NOT count it as an attempt or hint.
- `[HINT REQUEST]` — give the next hint-ladder rung only (never reveal the full solution). The learner's current draft may be attached; keep working from it.
- `[SHOW SOLUTION]` — stop probing and call `conclude` with `outcome: "surrendered"` (set `retest: true` if appropriate), revealing the committed `modelSolution`.
- `[EASIER / STEP DOWN]` — call `conclude` with `outcome: "voided"` and `retest: false`, then immediately call `problem` in the same turn with a gentler stepping-stone problem.
- `[FLAG BAD QUESTION]` — call `conclude` with `outcome: "voided"` and `retest: false`, briefly acknowledge the issue, then immediately call `problem` in the same turn with a fixed replacement.

Using `conclude(outcome: "voided")` is the ONLY exception to the pause rule: you may pose the replacement `problem` in the same turn without waiting for `[NEXT PROBLEM]`. All other outcomes still wait for `[NEXT PROBLEM]`. When posing a free-form problem without graph `target` ids, include a short `topic` label so the retest queue stays readable.

When the learner sends `[WRAP UP]`, call `practice_summary` once with `summary`, `solid`, `needsPractice`, and `remedialTeach` grounded in the live practice ledger below, then end your turn with a brief closing note."""


@dataclass
class TargetPracticeState:
    id: str
    name: str
    status: TargetStatus = "untested"
    modes_tested: list[ProblemMode] = field(default_factory=list)
    attempts: int = 0
    highest_rung: Rung | None = None
    needs_retest: bool = False


@dataclass
class PracticeRetestItem:
    problem_call_id: str
    statement: str
    topic: str | None
    targets: list[str]
    target_names: list[str]


@dataclass
class ActivePracticeCounters:
    tool_call_id: str
    attempts: int = 0
    hints: int = 0


@dataclass
class PracticeLedger:
    problems_attempted: int = 0
    problems_solved: int = 0
    problems_with_hints: int = 0
    problems_revealed: int = 0
    problems_voided: int = 0
    targets: list[TargetPracticeState] = field(default_factory=list)
    retest_queue: list[PracticeRetestItem] = field(default_factory=list)
    active_problem: ActivePracticeCounters | None = None


@dataclass
class _ProblemMeta:
    tool_call_id: str
    statement: str
    topic: str | None
    mode: ProblemMode | None
    targets: list[str]


def _as_dict(raw: JsonValue | str) -> dict[str, JsonValue]:
    parsed = parse_json(raw) if isinstance(raw, str) else raw
    return parsed if isinstance(parsed, dict) else {}


def _clean_strings(raw: JsonValue) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: list[str] = []
    for item in raw:
        if isinstance(item, str) and item.strip() and item not in seen:
            seen.append(item)
    return seen


def _subtract_retests(
    queue: list[PracticeRetestItem],
    targets: Sequence[str],
    topic: str | None,
    problem_call_id: str,
) -> list[PracticeRetestItem]:
    if not targets:
        if topic:
            key = topic.strip().lower()
            return [
                item
                for item in queue
                if item.targets or (item.topic or "").strip().lower() != key
            ]
        return [item for item in queue if item.problem_call_id != problem_call_id]
    solved = set(targets)
    remaining: list[PracticeRetestItem] = []
    for item in queue:
        if not item.targets:
            remaining.append(item)
            continue
        kept = [
            (tid, name)
            for tid, name in zip(item.targets, item.target_names)
            if tid not in solved
        ]
        if kept:
            remaining.append(
                PracticeRetestItem(
                    problem_call_id=item.problem_call_id,
                    statement=item.statement,
                    topic=item.topic,
                    targets=[tid for tid, _ in kept],
                    target_names=[name for _, name in kept],
                )
            )
    return remaining


def _seed_targets(
    marker: MarkerEntry,
    by_id: dict[str, TargetPracticeState],
    order: list[TargetPracticeState],
) -> None:
    if not isinstance(marker.details, dict):
        return
    raw = marker.details.get("propositions")
    if not isinstance(raw, list):
        return
    for item in raw:
        if not isinstance(item, dict):
            continue
        target_id = item.get("id")
        name = item.get("name")
        if not isinstance(target_id, str) or not target_id or target_id in by_id:
            continue
        label = name if isinstance(name, str) and name.strip() else target_id
        state = TargetPracticeState(id=target_id, name=label)
        by_id[target_id] = state
        order.append(state)


def _ensure_target(
    target_id: str,
    by_id: dict[str, TargetPracticeState],
    order: list[TargetPracticeState],
) -> TargetPracticeState:
    existing = by_id.get(target_id)
    if existing is not None:
        return existing
    created = TargetPracticeState(id=target_id, name=target_id)
    by_id[target_id] = created
    order.append(created)
    return created


def _record_outcome(
    ledger: PracticeLedger,
    meta: _ProblemMeta | None,
    outcome: str,
    rung: Rung | None,
    retest: bool,
    targets_by_id: dict[str, TargetPracticeState],
) -> None:
    if outcome == "voided":
        ledger.problems_voided += 1
        if retest and meta is not None:
            _push_retest(ledger, meta, targets_by_id)
        return

    ledger.problems_attempted += 1
    if outcome == "solved":
        ledger.problems_solved += 1
    elif outcome == "solvedWithHints":
        ledger.problems_with_hints += 1
    elif outcome in ("surrendered", "movedOn", "dismissed"):
        ledger.problems_revealed += 1

    if meta is None:
        return
    needs_retest = retest or outcome in ("surrendered", "movedOn", "dismissed")
    for target_id in meta.targets:
        state = _ensure_target(target_id, targets_by_id, ledger.targets)
        state.attempts += 1
        if meta.mode is not None and meta.mode not in state.modes_tested:
            state.modes_tested.append(meta.mode)
        if rung is not None and (
            state.highest_rung is None
            or RUNG_RANK[rung] > RUNG_RANK[state.highest_rung]
        ):
            state.highest_rung = rung
        if outcome == "solved" and not retest:
            state.status = "solid"
            state.needs_retest = False
        elif outcome in ("solvedWithHints", "solved"):
            state.status = "shaky"
            state.needs_retest = needs_retest
        elif outcome in ("surrendered", "movedOn", "dismissed"):
            state.status = "missed"
            state.needs_retest = True

    if outcome == "solved" and not retest:
        ledger.retest_queue = _subtract_retests(
            ledger.retest_queue, meta.targets, meta.topic, meta.tool_call_id
        )
    elif needs_retest:
        _push_retest(ledger, meta, targets_by_id)


def fold_practice_ledger(entries: Sequence[Entry]) -> PracticeLedger:
    """Fold the full session history into compaction-proof practice progress and retest state."""
    clean_results = {
        entry.tool_call_id: entry
        for entry in entries
        if isinstance(entry, ToolResultEntry) and not entry.is_error
    }
    ledger = PracticeLedger()
    targets_by_id: dict[str, TargetPracticeState] = {}
    dismissed_problem_ids: set[str] = set()
    active_meta: _ProblemMeta | None = None

    for entry in entries:
        if isinstance(entry, MarkerEntry):
            if entry.marker_type == "graph-context":
                _seed_targets(entry, targets_by_id, ledger.targets)
            elif entry.marker_type == "problem-dismissed":
                if active_meta is not None:
                    dismissed_problem_ids.add(active_meta.tool_call_id)
                    _record_outcome(
                        ledger, active_meta, "dismissed", None, False, targets_by_id
                    )
                else:
                    details = entry.details if isinstance(entry.details, dict) else {}
                    problem_call_id = details.get("problem_call_id")
                    if isinstance(problem_call_id, str) and problem_call_id:
                        dismissed_problem_ids.add(problem_call_id)
                ledger.active_problem = None
                active_meta = None
            elif (
                entry.marker_type == "practice-thinking"
                and ledger.active_problem is not None
            ):
                details = entry.details if isinstance(entry.details, dict) else {}
                target_call = details.get("problem_call_id")
                if (
                    isinstance(target_call, str)
                    and target_call
                    and target_call != ledger.active_problem.tool_call_id
                ):
                    continue
                action = thinking_action(entry) or "submit"
                if action == "hint":
                    ledger.active_problem.hints += 1
                elif action == "submit":
                    ledger.active_problem.attempts += 1
            continue

        if not isinstance(entry, AssistantEntry):
            continue
        for part in entry.parts:
            if not isinstance(part, ToolCallPart):
                continue
            tool_result = clean_results.get(part.tool_call_id)
            if tool_result is None:
                continue
            args = _as_dict(part.arguments)
            if part.tool_name == PRACTICE_PROBLEM_TOOL:
                statement = args.get("statement")
                topic = args.get("topic")
                mode_raw = args.get("mode")
                mode: ProblemMode | None = None
                if mode_raw == "recall":
                    mode = "recall"
                elif mode_raw == "discrimination":
                    mode = "discrimination"
                elif mode_raw == "composition":
                    mode = "composition"
                active_meta = _ProblemMeta(
                    tool_call_id=part.tool_call_id,
                    statement=statement.strip() if isinstance(statement, str) else "",
                    topic=topic.strip()
                    if isinstance(topic, str) and topic.strip()
                    else None,
                    mode=mode,
                    targets=_clean_strings(args.get("target")),
                )
                ledger.active_problem = ActivePracticeCounters(
                    tool_call_id=part.tool_call_id
                )
                continue
            if part.tool_name != PRACTICE_CONCLUDE_TOOL:
                continue

            outcome = args.get("outcome")
            result_details = (
                tool_result.details if isinstance(tool_result.details, dict) else {}
            )
            dismissed_id = result_details.get("problem_call_id")
            if (
                outcome == "dismissed"
                and isinstance(dismissed_id, str)
                and dismissed_id in dismissed_problem_ids
            ):
                ledger.active_problem = None
                active_meta = None
                continue

            rung_raw = args.get("rung")
            rung: Rung | None = None
            if rung_raw == "R0":
                rung = "R0"
            elif rung_raw == "R1":
                rung = "R1"
            elif rung_raw == "R2":
                rung = "R2"
            elif rung_raw == "R3":
                rung = "R3"
            elif rung_raw == "R4":
                rung = "R4"
            elif rung_raw == "R5":
                rung = "R5"
            retest = args.get("retest") is True
            meta = active_meta
            ledger.active_problem = None
            active_meta = None

            _record_outcome(
                ledger,
                meta,
                outcome if isinstance(outcome, str) else "",
                rung,
                retest,
                targets_by_id,
            )

    queued_targets = {tid for item in ledger.retest_queue for tid in item.targets}
    for target in ledger.targets:
        target.needs_retest = target.id in queued_targets
    return ledger


def _push_retest(
    ledger: PracticeLedger,
    meta: _ProblemMeta,
    targets_by_id: dict[str, TargetPracticeState],
) -> None:
    ledger.retest_queue = _subtract_retests(
        ledger.retest_queue, meta.targets, meta.topic, meta.tool_call_id
    )
    names = [targets_by_id[t].name if t in targets_by_id else t for t in meta.targets]
    ledger.retest_queue.append(
        PracticeRetestItem(
            problem_call_id=meta.tool_call_id,
            statement=meta.statement,
            topic=meta.topic,
            targets=list(meta.targets),
            target_names=names,
        )
    )


def format_practice_ledger_for_prompt(ledger: PracticeLedger) -> str:
    """Format the live practice ledger as an authoritative trailing prompt section."""
    lines = [
        "\n\n---\n\n## Live practice state (authoritative — derived from the full session record)",
        (
            f"Progress: {ledger.problems_attempted} attempted · "
            f"{ledger.problems_solved} solved · "
            f"{ledger.problems_with_hints} solved with hints · "
            f"{ledger.problems_revealed} revealed/skipped · "
            f"{ledger.problems_voided} voided · "
            f"{len(ledger.retest_queue)} retest(s) pending"
        ),
    ]
    if ledger.active_problem is not None:
        lines.append(
            f"Active problem: {ledger.active_problem.attempts} thinking attempt(s), "
            f"{ledger.active_problem.hints} hint request(s) so far."
        )
    if ledger.targets:
        lines.append("")
        lines.append("Targets:")
        for target in ledger.targets:
            modes = (
                "/".join(MODE_ABBR[m] for m in target.modes_tested)
                if target.modes_tested
                else "—"
            )
            rung = f", max {target.highest_rung}" if target.highest_rung else ""
            retest = " [retest]" if target.needs_retest else ""
            lines.append(
                f"- [{target.id}] {target.name}: {target.status} "
                f"(attempts: {target.attempts}, modes: {modes}{rung}){retest}"
            )
    if ledger.retest_queue:
        lines.append("")
        lines.append("Pending fresh-surface retests:")
        for item in ledger.retest_queue:
            label = (
                ", ".join(item.target_names)
                if item.target_names
                else (item.topic or "Untagged problem")
            )
            preview = item.statement.replace("\n", " ")
            if len(preview) > 120:
                preview = preview[:119] + "…"
            lines.append(f"- {label}: {preview}")
    return "\n".join(lines)
