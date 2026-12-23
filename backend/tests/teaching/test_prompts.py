import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import JsonValue

from verstehen.store.database import open_database
from verstehen.store.migrate import migrate
from verstehen.store.settings import SettingsStore
from verstehen.teaching.prompts import (
    PRACTICE_SHARED_FRAGMENTS,
    PROMPTS_DIR,
    PromptKind,
    compose_instructions,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_copied_prompt_tree_matches_learnharness_apart_from_approved_planning_lines():
    expected = json.loads((FIXTURES / "lh-prompt-hashes.json").read_text())
    actual = {}
    for path in PROMPTS_DIR.rglob("*.md"):
        rel = path.relative_to(PROMPTS_DIR)
        if (
            rel.parts[0] in ("chat", "code", "extraction")
            or "problem-first" in rel.parts
        ):
            continue
        text = path.read_text()
        if path.name == "10-planning.md":
            text = (
                text.replace(
                    "one reasoning step per node.",
                    "a single node may take one step or five.",
                )
                .replace(
                    "- 5–15 nodes: compress to what the path genuinely needs — wrong is never fine. What keeps a map readable is correct structure: find the unconditional truths underneath and hang everything off those.",
                    "- No size ceiling: as many nodes as the subject genuinely needs — elaborate is fine, wrong is not. What keeps a map readable isn't compression, it's correct structure: find the unconditional truths underneath and hang everything off those.",
                )
                .replace(
                    "Keep it to 5–15 nodes.",
                    "Size itself is free: the map is as elaborate as the subject needs.",
                )
                .replace(
                    "`quiz`, `explain`, or either when both are available;",
                    "the quizzing tool is one of `quiz` or `explain` depending on the mechanic the learner chose;",
                )
            )
        elif path.name == "10-probe-doctrine.md":
            text = text.replace(
                "available quizzing tool(s)",
                "available quizzing tool",
            )
        elif path.name == "20-question-tools.md":
            text = text.replace(
                "Two instruments. Graded quizzing (multiple choice, free recall, or both — depending on the quizzing mechanic the learner chose) for questions with a known correct answer; `ask_user_question` for everything else. Each tool's own description carries its mechanics — read it before first use. What the questions should BE is here.\n\n"
                "### Choosing between multiple choice and free recall\n\n"
                "When both tools are available (`probe` and `recall`, or `quiz` and `explain`), pick the format that best matches what you want from the learner. Use **multiple choice** (`probe` / `quiz`) when a small set of crisp, competing candidates or diagnostic misconceptions separates mental models cleanly (predicting a direction, sign, outcome, or distinguishing cases) and quick selection is enough. Use **free recall** (`recall` / `explain`) when you want the learner to generate the answer without cues — explaining *why*, constructing a step, stating a mechanism in their own words, or whenever showing options would give the answer away.",
                "Two instruments. The quiz tool (its exact name depends on the quizzing mechanic the learner chose — multiple choice or free recall) for questions with a known correct answer; `ask_user_question` for everything else. Each tool's own description carries its mechanics — read it before first use. What the questions should BE is here.",
            )
        actual[path.relative_to(PROMPTS_DIR).as_posix()] = hashlib.sha256(
            text.encode()
        ).hexdigest()
    assert actual == expected
    assert not (PROMPTS_DIR / "README.md").exists()


def test_teacher_composition_matches_learnharness_byte_for_byte_except_approved_edits(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            composed = await compose_instructions(
                SettingsStore(database), tmp_path, "teacher", asyncio.Lock()
            )
            assert (
                hashlib.sha256(composed.encode()).hexdigest()
                == (FIXTURES / "teacher-composition.sha256").read_text().strip()
            )

    asyncio.run(run())


@pytest.mark.parametrize("agent", ["prober", "teacher", "practice"])
def test_saved_session_evidence_prompt_follows_the_session_tools_switch(
    tmp_path: Path, agent: PromptKind
):
    evidence = (PROMPTS_DIR / "shared/18-saved-session-evidence.md").read_text()
    learning = (PROMPTS_DIR / "shared/17-learning-evidence.md").read_text()

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            lock = asyncio.Lock()
            on = await compose_instructions(settings_store, tmp_path, agent, lock)
            await settings_store.set("agent", {"session_tools": False})
            off = await compose_instructions(settings_store, tmp_path, agent, lock)
            assert evidence.strip() in on and evidence.strip() not in off
            assert learning.strip() in on and learning.strip() in off

    asyncio.run(run())


@pytest.mark.parametrize(
    "segment",
    ["system-prompt.md", "teacher/20-teaching.md", "shared/30-learner-files.md"],
)
@pytest.mark.parametrize(
    "case",
    [
        "switch_off",
        "switch_absent",
        "file_missing",
        "unreadable",
        "enabled",
        "enabled_empty",
        "fresh_edit",
        "non_boolean_switch",
    ],
)
def test_prompt_override_rules(tmp_path: Path, segment: str, case: str):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            default = await compose_instructions(
                settings_store, tmp_path, "teacher", asyncio.Lock()
            )
            source = (PROMPTS_DIR / segment).read_text().strip()
            override = tmp_path / "prompts" / segment
            override.parent.mkdir(parents=True)
            if case == "unreadable":
                override.mkdir()
            elif case != "file_missing":
                override.write_text(
                    " \n " if case == "enabled_empty" else " CUSTOM INSTRUCTIONS \n"
                )
            switches: dict[str, JsonValue] = (
                {}
                if case == "switch_absent"
                else {
                    segment: False
                    if case == "switch_off"
                    else 1
                    if case == "non_boolean_switch"
                    else True
                }
            )
            await settings_store.set("agent.prompts", switches)
            composed = await compose_instructions(
                settings_store, tmp_path, "teacher", asyncio.Lock()
            )
            if case in {
                "switch_off",
                "switch_absent",
                "file_missing",
                "unreadable",
                "non_boolean_switch",
            }:
                assert composed == default
            elif case == "enabled_empty":
                assert source not in composed
                assert "CUSTOM INSTRUCTIONS" not in composed
                assert composed == "\n\n---\n\n".join(
                    part for part in default.split("\n\n---\n\n") if part != source
                )
            else:
                assert composed == default.replace(source, "CUSTOM INSTRUCTIONS")
                if case == "fresh_edit":
                    override.write_text("UPDATED")
                    assert await compose_instructions(
                        settings_store, tmp_path, "teacher", asyncio.Lock()
                    ) == default.replace(source, "UPDATED")
                    await settings_store.set("agent.prompts", {segment: False})
                    assert (
                        await compose_instructions(
                            settings_store, tmp_path, "teacher", asyncio.Lock()
                        )
                        == default
                    )

    asyncio.run(run())


def test_default_prompt_is_read_once_per_root(tmp_path: Path, monkeypatch):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            store = SettingsStore(database)
            lock = asyncio.Lock()
            for root in (tmp_path / "first", tmp_path / "second"):
                (root / "teacher").mkdir(parents=True)
                (root / "shared").mkdir()
                source = root / "system-prompt.md"
                source.write_text(root.name)
                monkeypatch.setattr("verstehen.teaching.prompts.PROMPTS_DIR", root)
                first = await compose_instructions(store, tmp_path, "teacher", lock)
                assert first == root.name
                source.unlink()
                assert (
                    await compose_instructions(store, tmp_path, "teacher", lock)
                    == first
                )

    asyncio.run(run())


def test_prompt_discovery_filters_filenames_orders_segments_and_drops_empty_text(
    tmp_path: Path, monkeypatch
):
    source = tmp_path / "source"
    source.mkdir()
    (source / "system-prompt.md").write_text(" BASE \n")
    for directory in ("teacher", "shared"):
        (source / directory).mkdir()
    for name, text in {
        "20-second.md": " SECOND ",
        "10-first.md": "FIRST",
        "15-empty.md": " \n ",
        "README.md": "IGNORE",
        "1-bad name.md": "IGNORE",
        "30-wrong.txt": "IGNORE",
    }.items():
        (source / "teacher" / name).write_text(text)
    (source / "shared/01-appendix.md").write_text("APPENDIX")
    monkeypatch.setattr("verstehen.teaching.prompts.PROMPTS_DIR", source)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            await settings_store.set(
                "agent.prompts", {"../outside.md": True, "teacher/README.md": True}
            )
            assert (
                await compose_instructions(
                    settings_store, tmp_path, "teacher", asyncio.Lock()
                )
                == "BASE\n\n---\n\nFIRST\n\n---\n\nSECOND\n\n---\n\nAPPENDIX"
            )

    asyncio.run(run())


def test_practice_composition_omits_system_prompt_and_filters_shared_fragments(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            practice = await compose_instructions(
                settings_store, tmp_path, "practice", asyncio.Lock()
            )
            system_text = (PROMPTS_DIR / "system-prompt.md").read_text().strip()
            assert system_text not in practice

            practice_files = sorted(
                path.name
                for path in (PROMPTS_DIR / "practice").iterdir()
                if path.suffix == ".md"
            )
            assert practice_files == ["00-base.md", "10-doctrine.md"]
            expected_parts = [
                *(
                    (PROMPTS_DIR / "practice" / name).read_text().strip()
                    for name in practice_files
                ),
                *(
                    (PROMPTS_DIR / "shared" / name).read_text().strip()
                    for name in PRACTICE_SHARED_FRAGMENTS
                ),
            ]
            assert practice == "\n\n---\n\n".join(expected_parts)
            for excluded in (
                "20-question-tools.md",
                "25-confidence.md",
                "30-learner-files.md",
            ):
                assert (
                    PROMPTS_DIR / "shared" / excluded
                ).read_text().strip() not in practice

    asyncio.run(run())


def test_practice_prompt_overrides_replace_or_drop_segments(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            loop_override = tmp_path / "prompts" / "practice" / "10-doctrine.md"
            loop_override.parent.mkdir(parents=True)
            loop_override.write_text("CUSTOM PRACTICE LOOP")
            voice_override = tmp_path / "prompts" / "shared" / "10-voice.md"
            voice_override.parent.mkdir(parents=True)
            voice_override.write_text(" \n ")
            await settings_store.set(
                "agent.prompts",
                {
                    "practice/10-doctrine.md": True,
                    "shared/10-voice.md": True,
                },
            )
            practice = await compose_instructions(
                settings_store, tmp_path, "practice", asyncio.Lock()
            )
            assert "CUSTOM PRACTICE LOOP" in practice
            assert (
                PROMPTS_DIR / "practice" / "10-doctrine.md"
            ).read_text().strip() not in practice
            assert (
                PROMPTS_DIR / "shared" / "10-voice.md"
            ).read_text().strip() not in practice
            assert (
                PROMPTS_DIR / "shared" / "15-accuracy.md"
            ).read_text().strip() in practice

    asyncio.run(run())


def test_problem_first_composition_swaps_only_prober_and_teacher_fragments(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            lock = asyncio.Lock()

            teacher_default = await compose_instructions(
                settings_store, tmp_path, "teacher", lock
            )
            teacher_pf = await compose_instructions(
                settings_store,
                tmp_path,
                "teacher",
                lock,
                teaching_style="problem_first",
            )
            assert (
                PROMPTS_DIR / "teacher/problem-first/05-method.md"
            ).read_text().strip() in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/problem-first/10-planning.md"
            ).read_text().strip() in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/problem-first/20-teaching.md"
            ).read_text().strip() in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/05-method.md"
            ).read_text().strip() not in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/10-planning.md"
            ).read_text().strip() not in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/20-teaching.md"
            ).read_text().strip() not in teacher_pf
            assert (
                PROMPTS_DIR / "teacher/28-predictions.md"
            ).read_text().strip() in teacher_pf
            assert teacher_pf != teacher_default

            # Explicit first_principles matches default byte-for-byte.
            assert (
                await compose_instructions(
                    settings_store,
                    tmp_path,
                    "teacher",
                    lock,
                    teaching_style="first_principles",
                )
                == teacher_default
            )

            prober_pf = await compose_instructions(
                settings_store,
                tmp_path,
                "prober",
                lock,
                teaching_style="problem_first",
            )
            assert (
                PROMPTS_DIR / "prober/problem-first/10-probe-doctrine.md"
            ).read_text().strip() in prober_pf
            assert (
                PROMPTS_DIR / "prober/10-probe-doctrine.md"
            ).read_text().strip() not in prober_pf

            # Practice ignores teaching_style.
            assert await compose_instructions(
                settings_store,
                tmp_path,
                "practice",
                lock,
                teaching_style="problem_first",
            ) == await compose_instructions(settings_store, tmp_path, "practice", lock)

            # First-principles overrides do not clobber problem-first fragments.
            override = tmp_path / "prompts/teacher/05-method.md"
            override.parent.mkdir(parents=True)
            override.write_text("FIRST PRINCIPLES OVERRIDE")
            await settings_store.set("agent.prompts", {"teacher/05-method.md": True})
            assert "FIRST PRINCIPLES OVERRIDE" in await compose_instructions(
                settings_store, tmp_path, "teacher", lock
            )
            teacher_pf_with_override = await compose_instructions(
                settings_store,
                tmp_path,
                "teacher",
                lock,
                teaching_style="problem_first",
            )
            assert "FIRST PRINCIPLES OVERRIDE" not in teacher_pf_with_override
            assert (
                PROMPTS_DIR / "teacher/problem-first/05-method.md"
            ).read_text().strip() in teacher_pf_with_override

    asyncio.run(run())
