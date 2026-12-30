"""Usage (with the checkout's Python): seed.py WORKSPACE [--without math,code,cards,side] [--exchanges N].
Writes data/, script.json and manifest.json: a normal lesson (question cards, side chat) and others."""

import argparse
import asyncio
import json
import random
import re
import sys
from datetime import timedelta
from pathlib import Path

from bench import seed as bench

from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.migrate import migrate
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick, SettingsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)

LESSONS = [("Derivatives", "a"), ("Integrals", "b"), ("Series", "c"), ("Limits", "r")]
REPLIES, SIDE_REPLIES = 24, 16


def strip(text: str, without: set[str]) -> str:
    """The same prose with a feature removed, so a run's difference is that feature's cost."""
    if "code" in without:
        text = re.sub(r"\n\n```.*?```", "", text, flags=re.S)
    if "math" in without:
        text = re.sub(r"\n\n\$\$.*?\$\$", "", text, flags=re.S)
        text = re.sub(r"\$([^$\n]+)\$", r"\1", text)
    return text


def card(rng: random.Random, turn: int, without: set[str]) -> list:
    question = strip(f"What is the slope of $f(x) = x^{turn % 5 + 2}$ at 1?", without)
    options = [
        {
            "label": strip(f"${turn % 5 + 2}$, {bench.sentence(rng, 6)}", without),
            "value": "a",
        },
        {"label": bench.sentence(rng, 8), "value": "b"},
        {"label": bench.sentence(rng, 7), "value": "c"},
    ]
    explanation = strip(
        f"{bench.sentence(rng, 25)} So $f'(1) = {turn % 5 + 2}$.", without
    )
    call = ToolCallPart(
        tool_call_id=f"quiz-{turn}-{rng.random()}",
        tool_name="quiz",
        arguments={
            "question": question,
            "options": options,
            "explanation": explanation,
            "correctAnswer": "a",
            "type": "check",
            "nodeId": "step-1",
        },
    )
    result = ToolResultEntry(
        tool_call_id=call.tool_call_id,
        tool_name="quiz",
        text="{}",
        details={
            "kind": "quiz",
            "tool": "quiz",
            "question_type": "check",
            "question_text": question,
            "options": [
                {"index": i, "label": o["label"]} for i, o in enumerate(options, 1)
            ],
            "dont_know": False,
            "answers": [{"index": 1, "label": options[0]["label"], "value": "a"}],
            "correct": True,
            "confidence": 4,
            "explanation": explanation,
            "answered_at": "2026-01-01T00:00:00.000Z",
        },
    )
    return [AssistantEntry(parts=[call]), result]


def reply(number: int, without: set[str]) -> str:
    rng = random.Random(f"reply {number}")
    blocks = [bench.lesson_text(rng, turn) for turn in range(number, number + 6)]
    text = "\n\n".join([f"Reply {number} begins.", *blocks, f"REPLY-{number}-END"])
    return strip(text, without)


def side_text(rng: random.Random, n: int, without: set[str]) -> str:
    return strip(
        f"For $\\lim_{{h\\to 0}} \\frac{{f(x+h)-f(x)}}{{h}}$, "
        f"{bench.sentence(rng, 40)}\n\n$$2x + h$$\n\nSIDE-{n}-END",
        without,
    )


def script(without: set[str]) -> list[dict]:
    rng = random.Random("side")
    teacher = [
        {"role": "teacher", "text": reply(n, without)} for n in range(1, REPLIES + 1)
    ]
    side = [
        {"role": "sideQuestion", "text": side_text(rng, n, without)}
        for n in range(1, SIDE_REPLIES + 1)
    ]
    return teacher + side


async def seed(
    data_dir: Path, documents: Path, exchanges: int, without: set[str]
) -> dict:
    lessons = {}
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        settings = SettingsStore(database)
        for slot, model in (
            ("strong", "fake"),
            ("cheap", "fake-title"),
            ("vision", "fake"),
        ):
            await settings.set_model_slot(slot, ModelPick(account="fake", model=model))
        await settings.set("compaction_limit", 100_000_000)
        await settings.set(
            "graph",
            {"enabled": True, "rendering": True, "extraction_chunk_tokens": 10**8},
        )
        sessions, entries_store = SessionsStore(database), EntriesStore(database)
        for title, key in LESSONS:
            rng = random.Random(f"lesson {key}")
            count = exchanges if key in "ar" else 12
            created = await sessions.create(title, kind="teach")
            entries = bench.assessment() + bench.plan_entries()
            for turn in range(1, count + 1):
                entries.append(UserEntry(text=bench.sentence(rng, 10)))
                text = strip(bench.lesson_text(rng, turn), without)
                entries.append(AssistantEntry(parts=[TextPart(text=text)]))
                if turn % 4 == 2 and "cards" not in without:
                    entries += card(rng, turn, without)
            marker = f"LESSON-{key.upper()}-END"
            entries.append(UserEntry(text="Where did we land?"))
            entries.append(AssistantEntry(parts=[TextPart(text=marker)]))
            for offset, entry in enumerate(entries):
                entry.created_at = bench.EPOCH + timedelta(seconds=offset)
            await entries_store.append(created.id, entries)
            await SessionFilesStore(database).save_attachments(
                created.id, [AttachedPath(path=str(documents), kind="folder")]
            )
            lessons[key] = {"id": created.id, "marker": marker}
            if key == "a" and "side" not in without:
                await side_chat(database, entries_store, created.id, without)
    return lessons


async def side_chat(
    database, entries_store, session_id: str, without: set[str]
) -> None:
    rng = random.Random("saved side")
    saved = await entries_store.list(session_id)
    thread = SideThread(
        id="side-1",
        anchor=SideAnchor(entry_id=saved[-1].entry_id, block_text="LESSON-A-END"),
    )
    for index in range(8):
        asked = index % 2 == 0
        text = bench.sentence(rng, 18) if asked else side_text(rng, index, without)
        exchange = SideExchange(role="user" if asked else "assistant", text=text)
        await SideChatsStore(database).append(session_id, thread, exchange)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--without", default="")
    parser.add_argument("--exchanges", type=int, default=20)
    args = parser.parse_args()
    without = set(filter(None, args.without.split(",")))
    data_dir, documents = args.workspace / "data", args.workspace / "documents"
    for directory in (data_dir / "notes", documents):
        directory.mkdir(parents=True)
    bench.write_pdf(documents / bench.PDF_NAME, random.Random(7))
    (data_dir / "notes" / bench.NOTE_NAME).write_text("# Study notes\n\nSlopes.\n")
    lessons = asyncio.run(seed(data_dir, documents, args.exchanges, without))
    (args.workspace / "script.json").write_text(json.dumps(script(without)))
    manifest = {
        "lessons": lessons,
        "folder": documents.name,
        "pdf": bench.PDF_NAME,
        "pages": bench.PDF_PAGES,
        "note": bench.NOTE_NAME,
    }
    (args.workspace / "manifest.json").write_text(json.dumps(manifest))


if __name__ == "__main__":
    sys.exit(main())
