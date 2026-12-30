"""Usage (with a build's own Python): seed.py WORKSPACE. Writes data/, script.json, manifest.json."""

import asyncio
import json
import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bench import seed as bench

from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import AssistantEntry, EntriesStore, TextPart, UserEntry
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

# Title, key and exchanges. A is the lesson of the short scenario; R never gets a reply.
LESSONS = [
    ("Derivatives", "a", 20),
    ("Integrals", "b", 12),
    ("Series", "c", 12),
    ("Limits", "r", 20),
]
REPLIES, SIDE_REPLIES = 10, 10


def reply(number: int) -> str:
    rng = random.Random(f"reply {number}")
    blocks = [bench.lesson_text(rng, turn) for turn in range(number, number + 6)]
    return "\n\n".join([f"Reply {number} begins.", *blocks, f"REPLY-{number}-END"])


def script() -> list[dict]:
    rng = random.Random("side")
    teacher = [{"role": "teacher", "text": reply(n)} for n in range(1, REPLIES + 1)]
    side = [
        {
            "role": "sideQuestion",
            "text": f"For $\\lim_{{h\\to 0}} \\frac{{f(x+h)-f(x)}}{{h}}$, "
            f"{bench.sentence(rng, 40)}\n\n$$2x + h$$\n\nSIDE-{n}-END",
        }
        for n in range(1, SIDE_REPLIES + 1)
    ]
    return teacher + side


async def seed(data_dir: Path, documents: Path) -> dict:
    rng = random.Random(42)
    sessions_by_key = {}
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
        for title, key, exchanges in LESSONS:
            created = await sessions.create(title, kind="teach")
            entries = bench.assessment() + bench.plan_entries()
            for turn in range(1, exchanges + 1):
                entries.append(UserEntry(text=bench.sentence(rng, 10)))
                entries.append(
                    AssistantEntry(parts=[TextPart(text=bench.lesson_text(rng, turn))])
                )
            marker = f"LESSON-{key.upper()}-END"
            entries.append(UserEntry(text="Where did we land?"))
            entries.append(AssistantEntry(parts=[TextPart(text=marker)]))
            for offset, entry in enumerate(entries):
                entry.created_at = bench.EPOCH + timedelta(seconds=offset)
            await entries_store.append(created.id, entries)
            await SessionFilesStore(database).save_attachments(
                created.id, [AttachedPath(path=str(documents), kind="folder")]
            )
            sessions_by_key[key] = {"id": created.id, "marker": marker}
        first = sessions_by_key["a"]["id"]
        saved = await entries_store.list(first)
        thread = SideThread(
            id="side-1",
            anchor=SideAnchor(entry_id=saved[-1].entry_id, block_text="LESSON-A-END"),
        )
        for index in range(8):
            exchange = SideExchange(
                role="user" if index % 2 == 0 else "assistant",
                text=bench.sentence(rng, 18),
            )
            await SideChatsStore(database).append(first, thread, exchange)
    return sessions_by_key


def main() -> None:
    workspace = Path(sys.argv[1])
    data_dir, documents = workspace / "data", workspace / "documents"
    for directory in (data_dir / "notes", documents):
        directory.mkdir(parents=True)
    bench.write_pdf(documents / bench.PDF_NAME, random.Random(7))
    (data_dir / "notes" / bench.NOTE_NAME).write_text("# Study notes\n\nSlopes.\n")
    lessons = asyncio.run(seed(data_dir, documents))
    (workspace / "script.json").write_text(json.dumps(script()))
    manifest = {
        "lessons": lessons,
        "folder": documents.name,
        "pdf": bench.PDF_NAME,
        "pages": bench.PDF_PAGES,
        "note": bench.NOTE_NAME,
    }
    (workspace / "manifest.json").write_text(json.dumps(manifest))


if __name__ == "__main__":
    main()
