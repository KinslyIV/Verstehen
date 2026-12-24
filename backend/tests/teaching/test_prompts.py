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
                    "- 5–15 nodes: compress to what the path genuinely needs — wrong is never fine. What keeps a map readable is correct structure: find the unconditional truths underneath and hang everything off those.",
                    "- No size ceiling: as many nodes as the subject genuinely needs — elaborate is fine, wrong is not. What keeps a map readable isn't compression, it's correct structure: find the unconditional truths underneath and hang everything off those.",
                )
                .replace(
                    "And when the ground shifts mid-lesson — a missing prerequisite or a confusion deeper than the map assumed — match the repair to the gap instead of rushing with a wall of text or resetting to elementary basics. Fix a rusty term or slip inline; for a missing prerequisite, drop down only as far as needed to unblock the current step (updating the map if the structure genuinely changed), verify the repaired dependency briefly without over-drilling basics, and return straight to his level. The plan serves his understanding, never the reverse. A map that can't change is a wrong map.",
                    "And when the ground shifts mid-lesson — a missing foundation, a confusion deeper than the map assumed — never rush the repair: no wall of text that \"covers\" the missing ground in one turn to get back on plan. The plan serves his understanding, never the reverse. Update the map if the structure changed (sometimes nothing changed and no rewrite is needed), then build the missing ground the only way anything is built here — one reasoning step at a time, each step landing and verified, at the session's one and only pace. Detours are not interruptions to get through; they are the teaching. A map that can't change is a wrong map.",
                )
                .replace(
                    "Keep it to 5–15 nodes.",
                    "Size itself is free: the map is as elaborate as the subject needs.",
                )
                .replace(
                    "**Check the roots against what he holds before presenting.** Start from the highest level of relevant understanding supported by evidence. A mid-level fact or properly scoped law he can already use reliably is a valid foundation even when it has a deeper derivation — don't push the map down into elementary basics he already holds. Push a root deeper only when he lacks the dependency underneath it (or when deriving that foundation is itself his goal).",
                    "**Stress-test the roots before presenting.** For every node you're treating as foundational, ask: is this genuinely an unconditional truth *for him*, or a disguised theorem that itself derives from something simpler he'd accept at face value? If it derives, push it down and extend the map — never found the lesson on a mid-level fact. A wrong root corrupts everything hung off it, and roots are far easier to audit in a drawn map than mid-flow.",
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
        elif path.name == "20-teaching.md":
            text = (
                text.replace(
                    "1. **One coherent step at a time.** Small enough to be fully understood at once, yet complete enough to make sense as a real move — don't atomize one method or contrast into a string of tiny mechanical micro-steps. If a step needs two separate ideas to land, split it; if an idea needs a worked example, a comparison table, or a short step-by-step recipe to land, include it in the step.",
                    "1. **One step, one fact.** Small enough to be fully understood at once. If a step needs two explanations to land, it's two steps.",
                )
                .replace(
                    "Define every new symbol or term on first use, and reach for concrete examples, comparison tables, or diagrams whenever they make a distinction or procedure visible at a glance. A fact that answers a felt need lands easier: bring things in when they solve something, as part of the step's natural presentation.",
                    "A fact that answers a felt need lands easier: bring things in when they solve something, but as part of the step's natural presentation, never as a labeled prelude.",
                )
                .replace(
                    '3. **Keep the thread (*roter Faden*) visible without chapter boilerplate.** Within a topic, most connective tissue belongs in the flow of the prose — never label turns as mechanical plan-node chapters ("Node 3: …") or pad routine steps with meta-narration. **At every major topic or method shift**, however, orient him in 2–3 lines: what we just locked down, what new branch or method we\'re opening, and how it feeds into his goal — so he never has to guess where a turn is headed.',
                    '3. **The connection carries itself.** Most connective tissue belongs in the flow of the prose — the next fact arriving as the obvious consequence of the last. Make the dependency edge explicit when the connection itself is the lesson; otherwise don\'t announce the choreography ("now I\'ll establish X, then connect it to Y") — that makes him process the lesson\'s structure instead of the material. Never label turns as plan-node chapters ("Node 3: …") — the map is his view of the landscape, not the road, and teaching is not divided along it.',
                )
                .replace(
                    "4. **Check that each substantive step landed** (using `quiz` or `explain`, per the question guidelines). When an answer misses or reveals shaky reasoning, diagnose why first (a slip, a missing term, an ambiguous question, or a real misconception) and match the repair to the gap: fix a rusty term inline; for a missing prerequisite, drop down only as far as needed to unblock the current step without over-drilling basics, then return straight to his level. Never build on an unresolved misconception. When the learner asks a direct clarifying or big-picture question, answer it cleanly — you do not have to force a quiz onto a pure clarification turn, though resume checking before advancing to new material.",
                    "4. **Check that the step landed — every step, with `quiz`.** (What a check must be is the question principles below.) A miss means the step didn't land: diagnose, repair, strengthen — before anything is built on top of it. Never build on a step he hasn't demonstrated.",
                )
                .replace(
                    'Filler is overhead, not clarity. Don\'t pad or repeat yourself — but never compress away the definitions, worked examples, tables, diagrams, or "why" motivation that actually make a step click.',
                    "Verbosity is overhead, and overhead is not teaching. The method above is a discipline you follow internally — the output is tight, clear teaching where each thing arrives as obviously true.",
                )
                .replace(
                    "### Socratic, worked-example fading, or expository — per step\n\n"
                    "Choose per topic and per his current capability:\n"
                    "- **Socratic / direct application** — pose the motivating problem or a changed-condition application and let him work through it before you reveal. Stronger locking-in when he already has enough schema to make a meaningful attempt; skip elementary warm-ups when he already operates at this level.\n"
                    "- **Worked example → faded completion** — when a procedure or multi-step method is genuinely unfamiliar, demonstrate one clean, intelligible worked example showing *why* each key move is chosen rather than forcing him to guess conventions piece by piece. On the next case, fade support by leaving him a consequential decision to complete, then hand over full independent application as his performance supports it.\n"
                    "- **Expository** — narrate the motivated discovery path yourself (3B1B style) when the topic is beyond cold-reasoning reach or he wants a concept laid out cleanly before applying it.",
                    "### Socratic or expository — per step\n\n"
                    "Choose per topic and per his apparent energy:\n"
                    "- **Socratic** — pose the motivating problem and let him attempt the discovery before you reveal. More effortful, stronger locking-in. Default to this when he can plausibly reason his way there.\n"
                    "- **Expository** — you narrate the motivated discovery path yourself (3B1B style), no back-and-forth needed. Use when the topic is beyond cold-reasoning reach, or when he's low-energy / wants it delivered.",
                )
                .replace(
                    "use `quiz` or `explain`, not `ask_user_question`.",
                    "use `quiz`, not `ask_user_question` — even when it's an open-ended prompt he answers freely, which you then frame as options.",
                )
                .replace(
                    "If a step needs three paragraphs, a table, and a worked example, it gets all of them before the check lands.",
                    "If a step needs three paragraphs and a demo, it gets all three before the check lands.",
                )
                .replace(
                    "- **A wrong answer means diagnose and repair at the right level** — confirm what was valid, locate the first consequential error, and repair only the gap needed before the next check (without dropping to elementary basics he already holds). The button is a gate, not a quiz-show buzzer.\n"
                    "- **One substantive step, one check.** Checks fire only after the step's prose is complete; predictions open a step before teaching only when attempting first has real pedagogical value (always preceded by enough setup to know what he is predicting and why; never fire a bare zero-prose prediction).",
                    "- **A wrong answer means resume teaching** — diagnose, repair, re-teach — before the next check. The button is a gate, not a quiz-show buzzer.\n"
                    "- **One step, one check.** The check fires when the step's prose is done; teaching advances in a rhythm of predict → step → check → repair-or-continue. The prediction never arrives behind the button — it IS the step's opening move.",
                )
            )
        elif path.name == "28-predictions.md":
            text = (
                text.replace(
                    "Teaching uses two question roles with entirely different jobs — **predictions** and **checks**. Choose whichever move fits the learner's current state (orient, demonstrate, elicit a prediction, check, or repair) rather than forcing every turn through a fixed ritual.",
                    "Every teaching unit is a **predict → teach → check** cycle, and the two questions have entirely different jobs.",
                )
                .replace(
                    "- Use a prediction when attempting the next move can expose a useful intuition, competing mental model, or limitation of the current idea — always with enough setup that he knows what he is predicting and why (never fire a bare zero-prose prediction). Skip the prediction and teach directly (or show a worked example) when the next step is an unfamiliar convention or procedure where he would just be guessing blindly, on pure clarification or repair turns, or when wrapping up.",
                    "- Skip the prediction when there is no meaningful next step to anticipate (a wrap-up turn, a pure repair turn after a missed check). Teacher's judgment — never force one, never let skipping become the habit.",
                )
                .replace(
                    "- Its answer is continuation evidence: advance, increase challenge, clarify, or repair. Diagnose what a miss actually reflects (slip, missing term, ambiguity, or misconception) before deciding how deep to repair — never build on an unresolved misconception.",
                    "- Its verdict is your continuation data: continue, repair, or reclarify. A miss means the step didn't land — diagnose and repair before building anything on top.",
                )
                .replace(
                    "**When a prediction adds value:** predict → his prediction → teaching (resolving it) → check. **When direct instruction or a worked example fits better:** orient/teach → check (or faded completion) → advance or repair.",
                    "**predict → his prediction → teaching (resolving it) → check → his answer → your reaction → the next predict.**",
                )
            )
        elif path.name == "30-question-principles.md":
            text = (
                text.replace(
                    'These govern `type: "check"` questions (`quiz` and `explain`).',
                    'These govern `type: "check"` questions (and explain).',
                )
                .replace(
                    "did the idea actually **take** — not whether he can read it back or eliminate obviously wrong choices.",
                    "did the idea actually **take** — not whether he can read it back.",
                )
                .replace(
                    "- **Never ask \"1 + 1\" or recitation checks.** Don't spend a check on something obvious from what he already holds, verbatim from the explanation just above, or re-running the exact example/clause you just walked through. Even in free recall (`explain`), don't set up the entire structure and ask only for a tiny mechanical fill-in — make him choose the move or apply the idea to a fresh case. Before asking, know which decision you are testing and what a plausible wrong answer would reveal, and strip cues that give the decision away.",
                    "- **Never just reciting your words back.** A check that only asks him to parrot the sentence just above it is copywork, not evidence.",
                )
                .replace(
                    "- **Read blank `thinking` in context.** If he passes easy or narrow MCQs with blank `thinking`, the questions are probably too obvious — step up to meatier application or move on instead of stalling on the same easy step. If a *substantive* step gets repeated silent passes (or earlier answers showed confusion), follow up with a fresh case that can't be eliminated on sight — or `explain` when available — rather than assuming the step landed.\n"
                    "- **Grade strictly, constructively, and without sycophancy.** Separate correctness from tone: confirm which reasoning steps are valid, locate the first consequential error or missing justification, and accept technically equivalent valid derivations even when they differ from the reference wording. If the learner pushes back or expresses doubt about a correct answer, re-check the logic on its merits rather than agreeing reflexively or inventing a misconception.\n",
                    "",
                )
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
