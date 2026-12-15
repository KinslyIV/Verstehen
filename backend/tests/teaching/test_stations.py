import asyncio
import json
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from backend.tests.session.test_turns import turn_service_context
from backend.tests.teaching.test_practice import (
    PROBLEM,
    calls,
    run_turn,
    scripted_stream,
    text_input,
)
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.context import GraphContext, graph_context_message
from verstehen.session.stations import StationPlan, StationService
from verstehen.store.database import open_database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.graph import (
    GraphNode,
    GraphStore,
    ProvenancePoint,
    SourceFolder,
    SourcePlacement,
)
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.teaching.practice.state import (
    new_problem_dismissed_marker,
)


class Lab:
    """Stores and service on a temporary database, with seeding helpers."""

    def __init__(self, database):
        self.sessions = SessionsStore(database)
        self.entries = EntriesStore(database)
        self.graph = GraphStore(database)
        self.service = StationService(self.sessions, self.entries, self.graph)
        self.calls = 0

    async def lesson(self, entries: list[Entry], title: str = "Lesson") -> str:
        session = await self.sessions.create(title)
        await self.entries.append(session.id, entries)
        return session.id

    async def idea(self, id: str, *points: tuple[str, str]) -> None:
        async with self.graph.transaction() as ledger:
            ledger.nodes.append(
                GraphNode(
                    id=id,
                    name=f"Idea {id}",
                    statement=f"{id} holds.",
                    provenance=[
                        ProvenancePoint(session_id=s, message_id=m) for s, m in points
                    ],
                )
            )

    async def practice(
        self, *entries: Entry, link: tuple[str, str] | None = None
    ) -> str:
        session = await self.sessions.create("Practice", kind="practice")
        context = None
        if link is not None:
            context = GraphContext.model_validate(
                {
                    "propositions": [{"id": "x", "name": "x", "statement": "x"}],
                    "station": {"session_id": link[0], "station_id": link[1]},
                }
            )
        marker = [await graph_context_message(context, self.graph)] if context else []
        await self.entries.append(session.id, [*marker, *entries])
        return session.id

    async def pose_and_conclude(
        self,
        target: list[str] | str | None,
        outcome: str,
        *,
        pose_error: bool = False,
        conclude_error: bool = False,
        mode: str = "recall",
        rung: str | None = None,
        miss_class: str | None = None,
        at: str = "2026-12-01T10:00:00Z",
    ) -> list[Entry]:
        self.calls += 1
        n = self.calls
        arguments: dict = {"statement": "s", "mode": mode, "modelSolution": "m"}
        if target is not None:
            arguments["target"] = target
        concluded = {"outcome": outcome, "rung": rung, "missClass": miss_class}
        return [
            assistant_calling(("problem", f"p{n}", arguments), id=f"problem-{n}"),
            ToolResultEntry(
                tool_call_id=f"p{n}",
                tool_name="problem",
                text="ok",
                is_error=pose_error,
            ),
            assistant_calling(("conclude", f"c{n}", concluded)),
            ToolResultEntry(
                tool_call_id=f"c{n}",
                tool_name="conclude",
                text="ok",
                is_error=conclude_error,
                created_at=datetime.fromisoformat(at),
            ),
        ]


def run(scenario: Callable[[Lab], Awaitable[None]], tmp_path: Path) -> None:
    async def main() -> None:
        async with open_database(tmp_path / "stations.db") as database:
            await migrate(database)
            await scenario(Lab(database))

    asyncio.run(main())


def assistant_calling(*calls: tuple[str, str, dict | str], id: str | None = None):
    parts = [
        ToolCallPart(tool_call_id=call_id, tool_name=name, arguments=arguments)
        for name, call_id, arguments in calls
    ]
    entry = AssistantEntry(parts=parts or [TextPart(text="prose")])
    return entry if id is None else entry.model_copy(update={"entry_id": id})


def teacher(id: str, *node_ids: str) -> AssistantEntry:
    calls = [("quiz", f"{id}-{n}", {"nodeId": n}) for n in node_ids]
    return assistant_calling(*calls, id=id)


def plan(
    nodes: list[str], edges: Sequence[tuple[str, str]] = (), call_id: str = "plan"
) -> list[Entry]:
    tree = {
        "nodes": [
            {"id": n, "title": f"Station {n}", "summary": f"About {n}"} for n in nodes
        ],
        "edges": [{"from": a, "to": b} for a, b in edges],
        "version": 1,
    }
    return [
        assistant_calling(("plan_init", call_id, {})),
        ToolResultEntry(
            tool_call_id=call_id,
            tool_name="plan_init",
            text="ok",
            details={"ok": True, "tree": tree},
        ),
    ]


async def stations_of(lab: Lab, session_id: str) -> StationPlan:
    result = await lab.service.plan(session_id)
    assert result is not None
    return result


def idea_ids(plan: StationPlan) -> dict[str, list[str]]:
    return {s.id: [i.id for i in s.ideas] for s in plan.stations}


def test_stations_list_prerequisites_first_then_plan_order(tmp_path: Path):
    async def scenario(lab: Lab):
        entries = plan(["a", "b", "c", "d"], [("c", "a"), ("d", "b")])
        session = await lab.lesson(entries)
        result = await stations_of(lab, session)
        assert [s.id for s in result.stations] == ["c", "a", "d", "b"]

    run(scenario, tmp_path)


def test_an_idea_goes_to_the_first_tag_of_its_teacher_message(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a", "b"]), teacher("m1", "b", "a")])
        await lab.idea("n1", (session, "m1"))
        assert idea_ids(await stations_of(lab, session)) == {"a": [], "b": ["n1"]}

    run(scenario, tmp_path)


def test_an_idea_taught_before_the_plan_is_not_placed(tmp_path: Path):
    async def scenario(lab: Lab):
        probe = assistant_calling(id="probe")
        session = await lab.lesson([probe, *plan(["a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "probe"))
        result = await stations_of(lab, session)
        assert [i.id for i in result.not_placed] == ["n1"]
        assert idea_ids(result) == {"a": []}

    run(scenario, tmp_path)


def test_an_untagged_message_after_the_plan_joins_the_next_tag_else_the_last_before(
    tmp_path: Path,
):
    async def scenario(lab: Lab):
        session = await lab.lesson(
            [
                *plan(["a", "b"]),
                assistant_calling(id="before-a"),
                teacher("m1", "a"),
                assistant_calling(id="between"),
                teacher("m2", "b"),
                assistant_calling(id="tail"),
            ]
        )
        await lab.idea("n1", (session, "before-a"))
        await lab.idea("n2", (session, "between"))
        await lab.idea("n3", (session, "tail"))
        assert idea_ids(await stations_of(lab, session)) == {
            "a": ["n1"],
            "b": ["n2", "n3"],
        }

    run(scenario, tmp_path)


def test_ideas_without_a_usable_message_are_not_placed(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
        await lab.idea("unknown", (session, "missing"))
        await lab.idea("empty", (session, ""))
        result = await stations_of(lab, session)
        assert [i.id for i in result.not_placed] == ["unknown", "empty"]

    run(scenario, tmp_path)


def test_a_plan_without_any_tag_places_nothing(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), assistant_calling(id="m1")])
        await lab.idea("n1", (session, "m1"))
        assert [i.id for i in (await stations_of(lab, session)).not_placed] == ["n1"]

    run(scenario, tmp_path)


def test_a_replaced_plan_ignores_tags_of_removed_stations(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson(
            [
                assistant_calling(id="intro"),
                *plan(["old"], call_id="first"),
                teacher("m1", "old"),
                *plan(["a", "b"], call_id="second"),
                teacher("m2", "b"),
            ]
        )
        await lab.idea("n0", (session, "intro"))
        await lab.idea("n1", (session, "m1"))
        await lab.idea("n2", (session, "m2"))
        result = await stations_of(lab, session)
        assert idea_ids(result) == {"a": [], "b": ["n1", "n2"]}
        assert [i.id for i in result.not_placed] == ["n0"]

    run(scenario, tmp_path)


def test_an_idea_in_several_lessons_is_placed_in_each_by_its_own_provenance(
    tmp_path: Path,
):
    async def scenario(lab: Lab):
        first = await lab.lesson([*plan(["a", "b"]), teacher("m1", "a")])
        second = await lab.lesson([*plan(["a", "b"]), teacher("m2", "b")])
        await lab.idea("n1", (first, "nope"), (first, "m1"), (second, "m2"))
        assert idea_ids(await stations_of(lab, first)) == {"a": ["n1"], "b": []}
        assert idea_ids(await stations_of(lab, second)) == {"a": [], "b": ["n1"]}

    run(scenario, tmp_path)


async def solved_state(lab: Lab, practice_entries: Sequence[Entry]):
    session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
    await lab.idea("n1", (session, "m1"))
    await lab.idea("n2", (session, "m1"))
    await lab.practice(*practice_entries)
    station = (await stations_of(lab, session)).stations[0]
    return station.status, [i.solved for i in station.ideas]


def test_solved_and_hinted_conclusions_count_for_each_distinct_target(tmp_path: Path):
    async def scenario(lab: Lab):
        entries = [
            *await lab.pose_and_conclude(["n1", "n1", "Idea n2"], "solved"),
            *await lab.pose_and_conclude(["n1"], "solvedWithHints"),
        ]
        assert await solved_state(lab, entries) == ("completed", [2, 1])

    run(scenario, tmp_path)


def test_moved_on_and_surrendered_count_as_attempted_not_solved(tmp_path: Path):
    async def scenario(lab: Lab):
        entries = [*await lab.pose_and_conclude(["n1", "n2"], "movedOn")]
        assert await solved_state(lab, entries) == ("in_progress", [0, 0])

    run(scenario, tmp_path)


def test_a_dismissed_problem_counts_as_neither_and_clears_the_targets(tmp_path: Path):
    async def scenario(lab: Lab):
        posed = (await lab.pose_and_conclude(["n1"], "solved"))[:2]
        entries = [
            *posed,
            new_problem_dismissed_marker("p1"),
            assistant_calling(("conclude", "late", {"outcome": "solved"})),
            ToolResultEntry(tool_call_id="late", tool_name="conclude", text="ok"),
            *await lab.pose_and_conclude(["n2"], "dismissed"),
        ]
        assert await solved_state(lab, entries) == ("ready", [0, 0])

    run(scenario, tmp_path)


def test_failed_calls_and_unknown_targets_change_nothing(tmp_path: Path):
    async def scenario(lab: Lab):
        entries = [
            *await lab.pose_and_conclude(["n1"], "solved", pose_error=True),
            *await lab.pose_and_conclude(["n1"], "solved", conclude_error=True),
            *await lab.pose_and_conclude(["nope"], "solved"),
            *await lab.pose_and_conclude(None, "solved"),
        ]
        assert await solved_state(lab, entries) == ("ready", [0, 0])

    run(scenario, tmp_path)


def test_arguments_saved_as_a_json_string_are_read(tmp_path: Path):
    async def scenario(lab: Lab):
        entries = [
            assistant_calling(("problem", "p", json.dumps({"target": ["n1"]}))),
            ToolResultEntry(tool_call_id="p", tool_name="problem", text="ok"),
            assistant_calling(("conclude", "c", json.dumps({"outcome": "solved"}))),
            ToolResultEntry(tool_call_id="c", tool_name="conclude", text="ok"),
        ]
        assert await solved_state(lab, entries) == ("in_progress", [1, 0])

    run(scenario, tmp_path)


def test_a_station_is_upcoming_ready_in_progress_then_completed(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["empty", "a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "m1"))
        await lab.idea("n2", (session, "m1"))

        async def statuses() -> list[str]:
            return [s.status for s in (await stations_of(lab, session)).stations]

        assert await statuses() == ["upcoming", "ready"]
        await lab.practice(*await lab.pose_and_conclude(["n1"], "solved"))
        assert await statuses() == ["upcoming", "in_progress"]
        await lab.practice(*await lab.pose_and_conclude(["n2"], "solved"))
        assert await statuses() == ["upcoming", "completed"]

    run(scenario, tmp_path)


def test_a_linked_practice_session_makes_the_station_resumable_newest_first(
    tmp_path: Path,
):
    async def scenario(lab: Lab):
        session = await lab.lesson(
            [*plan(["a", "b"]), teacher("m1", "a"), teacher("m2", "b")]
        )
        await lab.idea("n1", (session, "m1"))
        await lab.idea("n2", (session, "m2"))
        await lab.practice(link=(session, "a"))
        newest = await lab.practice(link=(session, "a"))
        await lab.practice(link=("other", "a"))
        stations = (await stations_of(lab, session)).stations
        assert [(s.status, s.resume_session_id) for s in stations] == [
            ("in_progress", newest),
            ("ready", None),
        ]

    run(scenario, tmp_path)


def test_a_completed_station_offers_no_resume(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "m1"))
        await lab.practice(
            *await lab.pose_and_conclude(["n1"], "solved"), link=(session, "a")
        )
        station = (await stations_of(lab, session)).stations[0]
        assert (station.status, station.resume_session_id) == ("completed", None)

    run(scenario, tmp_path)


def test_the_station_link_is_saved_in_the_marker_and_leaves_the_model_text_alone(
    tmp_path: Path,
):
    async def scenario(lab: Lab):
        await lab.idea("n1")
        picks = [{"id": "n1", "name": "Idea n1", "statement": "n1 holds."}]
        plain = await graph_context_message(
            GraphContext.model_validate({"propositions": picks}), lab.graph
        )
        linked = await graph_context_message(
            GraphContext.model_validate(
                {
                    "propositions": picks,
                    "station": {"session_id": "s", "station_id": "a"},
                }
            ),
            lab.graph,
        )
        assert isinstance(plain.details, dict) and isinstance(linked.details, dict)
        assert linked.content == plain.content
        assert linked.details == {
            **plain.details,
            "station": {"session_id": "s", "station_id": "a"},
        }
        assert "station" not in plain.details

    run(scenario, tmp_path)


def test_deleting_a_practice_session_removes_its_link(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "m1"))
        practice = await lab.practice(link=(session, "a"))
        assert (await stations_of(lab, session)).stations[0].status == "in_progress"
        await lab.sessions.delete(practice)
        assert (await stations_of(lab, session)).stations[0].status == "ready"

    run(scenario, tmp_path)


def test_only_lessons_with_a_successful_plan_are_listed_newest_first(tmp_path: Path):
    async def scenario(lab: Lab):
        first = await lab.lesson(plan(["a"]), "First")
        await lab.lesson([assistant_calling(id="x")], "No plan")
        failed = ToolResultEntry(
            tool_call_id="plan", tool_name="plan_init", text="no", is_error=True
        )
        await lab.lesson([failed], "Failed plan")
        second = await lab.lesson(plan(["b"]), "Second")
        await lab.practice(*plan(["c"]))
        await lab.entries.append(first, [assistant_calling(id="touch")])
        listed = (await lab.service.lessons()).lessons
        assert [(s.session_id, s.title) for s in listed] == [
            (first, "First"),
            (second, "Second"),
        ]

    run(scenario, tmp_path)


def test_the_stations_api_lists_lessons_and_returns_one_plan(tmp_path: Path):
    app = create_app(Settings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:
        assert client.get("/api/stations").json() == {"lessons": []}
        assert client.portal is not None
        service = app.state.session_service

        async def seed() -> tuple[str, str, str]:
            lesson = (await service.sessions_store.create("Calculus")).id
            await service.entries_store.append(
                lesson, [*plan(["a"]), teacher("m1", "a")]
            )
            chat = (await service.sessions_store.create("Chat", kind="chat")).id
            bare = (await service.sessions_store.create("Bare")).id
            async with service.graph_store.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(
                        id="n1",
                        name="Limit",
                        statement="Limits exist.",
                        provenance=[
                            ProvenancePoint(session_id=lesson, message_id="m1")
                        ],
                    )
                )
            return lesson, chat, bare

        lesson, chat, bare = client.portal.call(seed)
        assert client.get("/api/stations").json() == {
            "lessons": [{"session_id": lesson, "title": "Calculus"}]
        }
        body = client.get(f"/api/stations/{lesson}").json()
        assert body["title"] == "Calculus"
        assert body["not_placed"] == []
        assert body["stations"] == [
            {
                "id": "a",
                "title": "Station a",
                "summary": "About a",
                "status": "ready",
                "resume_session_id": None,
                "problems": 0,
                "last_practiced": None,
                "ideas": [
                    {
                        "id": "n1",
                        "name": "Limit",
                        "statement": "Limits exist.",
                        "solved": 0,
                        "modes": {"recall": 0, "discrimination": 0, "composition": 0},
                        "independent": 0,
                        "with_hints": 0,
                        "last_practiced": None,
                    }
                ],
            }
        ]
        assert (body["folder_id"], body["attempts"]) == (None, [])
        for missing in ("absent", chat, bare):
            assert client.get(f"/api/stations/{missing}").status_code == 404


def test_creating_a_session_with_a_station_saves_the_link_in_its_marker(tmp_path: Path):
    app = create_app(Settings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:
        assert client.portal is not None
        entries = app.state.session_service.entries_store

        async def seed() -> None:
            async with app.state.session_service.graph_store.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(id="n1", name="Limit", statement="Limits exist.")
                )

        client.portal.call(seed)
        created = client.post(
            "/api/sessions",
            json={
                "kind": "practice",
                "graph_context": {
                    "propositions": [
                        {"id": "n1", "name": "Limit", "statement": "Limits exist."}
                    ],
                    "station": {"session_id": "lesson", "station_id": "a"},
                },
            },
        )
        saved = client.portal.call(entries.list, created.json()["id"])
        marker = saved[0]
        assert isinstance(marker, MarkerEntry)
        assert isinstance(marker.details, dict)
        assert marker.details["station"] == {"session_id": "lesson", "station_id": "a"}


def test_a_station_session_keeps_its_title_and_other_sessions_still_get_one(
    tmp_path: Path,
):
    async def scenario():
        model, _ = scripted_stream(
            calls(("problem", PROBLEM, "p1")), calls(("problem", PROBLEM, "p2"))
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            started: list[str] = []
            service.title_service.start = lambda session_id, first_message: (
                started.append(session_id)
            )
            linked = await service.sessions_store.create(
                "Practice: Limits", kind="practice"
            )
            plain = await service.sessions_store.create("Drill", kind="practice")
            context = GraphContext.model_validate(
                {
                    "propositions": [{"id": "x", "name": "x", "statement": "x"}],
                    "station": {"session_id": "lesson", "station_id": "a"},
                }
            )
            marker = await graph_context_message(context, service.graph_store)
            await service.entries_store.append(linked.id, [marker])
            await run_turn(service, linked.id, text_input("Let's practice"))
            await run_turn(service, plain.id, text_input("Drill me"))
            assert started == [plain.id]

    asyncio.run(scenario())


def test_attempts_keep_mode_outcome_rung_and_miss_class_newest_first(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "m1"))
        await lab.idea("n2", (session, "m1"))
        practice = await lab.practice(
            *await lab.pose_and_conclude(["n1"], "solved", at="2026-12-01T10:00:00Z"),
            *await lab.pose_and_conclude(
                ["n1"],
                "solvedWithHints",
                mode="composition",
                rung="R2",
                miss_class="cue",
                at="2026-12-03T10:00:00Z",
            ),
            *await lab.pose_and_conclude(
                ["n1"], "movedOn", mode="discrimination", at="2026-12-02T10:00:00Z"
            ),
            *await lab.pose_and_conclude(["n2"], "dismissed"),
        )
        result = await stations_of(lab, session)
        assert [
            (a.problem_entry_id, a.mode, a.outcome, a.rung, a.miss_class)
            for a in result.attempts
        ] == [
            ("problem-2", "composition", "solvedWithHints", "R2", "cue"),
            ("problem-3", "discrimination", "movedOn", None, None),
            ("problem-1", "recall", "solved", None, None),
        ]
        assert {a.session_id for a in result.attempts} == {practice}
        station = result.stations[0]
        n1, n2 = station.ideas
        assert n1.modes.model_dump() == {
            "recall": 1,
            "discrimination": 1,
            "composition": 1,
        }
        assert (n1.solved, n1.independent, n1.with_hints) == (2, 1, 1)
        assert n1.last_practiced == datetime.fromisoformat("2026-12-03T10:00:00Z")
        assert (n2.last_practiced, n2.modes.recall) == (None, 0)
        assert (station.problems, station.last_practiced) == (3, n1.last_practiced)

    run(scenario, tmp_path)


def test_a_problem_on_several_ideas_counts_once_for_its_station(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson(
            [*plan(["a", "b"]), teacher("m1", "a"), teacher("m2", "b")]
        )
        await lab.idea("n1", (session, "m1"))
        await lab.idea("n2", (session, "m1"))
        await lab.idea("n3", (session, "m2"))
        await lab.practice(
            *await lab.pose_and_conclude(["n1", "n2", "n3"], "solved"),
        )
        result = await stations_of(lab, session)
        assert [s.problems for s in result.stations] == [1, 1]
        assert [i.modes.recall for s in result.stations for i in s.ideas] == [1, 1, 1]
        assert len(result.attempts) == 1

    run(scenario, tmp_path)


def test_attempts_on_ideas_outside_the_plan_are_left_out(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"]), teacher("m1", "a")])
        await lab.idea("n1", (session, "m1"))
        await lab.idea("elsewhere", ("other-lesson", "m9"))
        await lab.practice(*await lab.pose_and_conclude(["elsewhere"], "solved"))
        result = await stations_of(lab, session)
        assert (result.attempts, result.stations[0].problems) == ([], 0)

    run(scenario, tmp_path)


def test_the_plan_names_the_lesson_folder(tmp_path: Path):
    async def scenario(lab: Lab):
        session = await lab.lesson([*plan(["a"])])
        async with lab.graph.transaction() as ledger:
            ledger.organization.folders.append(
                SourceFolder(id="f", name="F", parent_id=None, created_at="x")
            )
            ledger.organization.placements[session] = SourcePlacement(folder_id="f")
        assert (await stations_of(lab, session)).folder_id == "f"

    run(scenario, tmp_path)
