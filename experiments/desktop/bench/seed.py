"""Synthetic, deterministic data written through the app's own stores, and the model script."""

import asyncio
import hashlib
import json
import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pymupdf

from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
    UserImage,
)
from verstehen.store.graph import (
    GraphChain,
    GraphNode,
    GraphStore,
    Position,
    ProvenancePoint,
)
from verstehen.store.migrate import migrate
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionKind, SessionsStore
from verstehen.store.settings import ModelPick, SettingsStore

REPOSITORY = Path(__file__).resolve().parents[3]
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)
EXCHANGES = 150
CHATS = 5
PDF_PAGES = 24
PDF_NAME = "bench.pdf"
SCANS_NAME = "scans.pdf"
NOTE_NAME = "study.md"
SCAN_SIZE = (1240, 1754)
RENDER_BATCH, RENDER_DPI = 6, 200
LESSON_CONTENT = [
    ("math", ".katex"),
    ("code", "pre"),
    ("images", "img"),
    ("plan diagram", '[data-testid="plan-block"] svg'),
    ("demo card", '[data-testid="demo-card"]'),
]
GRAPH_CLUSTERS, GRAPH_PER_CLUSTER = 12, 25
STREAM_CHUNKS, STREAM_DELAY_MS = 120, 25
DEMO_TITLE = "Secant slope"
WORDS = (
    "slope rate limit secant tangent derivative function interval point curve value "
    "change approach measure average instant proof bound series term vector matrix"
).split()


def demo_html() -> str:
    """The interactive demo of the job-demo verify flow."""
    script = REPOSITORY / "app" / "verify" / "scripts" / "job-demo.json"
    for reply in json.loads(script.read_text()):
        for call in reply.get("tool_calls", []):
            if call["name"] == "write_demo":
                return call["arguments"]["html"]
    raise ValueError(f"{script} has no write_demo call")


def sentence(rng: random.Random, words: int = 14) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(words)).capitalize() + "."


def lesson_text(rng: random.Random, turn: int) -> str:
    blocks = [
        f"**Step {turn}.** {sentence(rng)} For $f(x) = x^{{{turn % 5 + 2}}}$, {sentence(rng)}",
        f"$$\n\\int_0^{{{turn % 7 + 1}}} x^{{{turn % 4 + 1}}}\\,dx = "
        f"\\frac{{{turn % 7 + 1}^{{{turn % 4 + 2}}}}}{{{turn % 4 + 2}}}\n$$",
        f"- {sentence(rng, 8)}\n- {sentence(rng, 8)}\n- {sentence(rng, 8)}",
    ]
    if turn % 5 == 0:
        blocks.append(
            f"```python\ndef slope_{turn}(f, x, h=1e-6):\n"
            f'    """{sentence(rng, 6)}"""\n'
            "    return (f(x + h) - f(x)) / h\n```"
        )
    if turn % 10 == 0:
        rows = "\n".join(f"| {n} | {n**2} | {2 * n} |" for n in range(1, 6))
        blocks.append(f"| x | x² | slope |\n|---|---|---|\n{rows}")
    blocks.append(sentence(rng, 20))
    return "\n\n".join(blocks)


def write_image(data_dir: Path, index: int) -> UserImage:
    width, height = 640, 400
    pixels = bytes(
        channel
        for y in range(height)
        for x in range(width)
        for channel in ((x + index * 37) % 256, (y * 2) % 256, (x * y + index) % 256)
    )
    data = pymupdf.Pixmap(pymupdf.csRGB, width, height, pixels, False).tobytes("png")
    digest = hashlib.sha256(data).hexdigest()
    (data_dir / "images").mkdir(exist_ok=True)
    (data_dir / "images" / f"{digest}.png").write_bytes(data)
    return UserImage(sha256=digest, extension="png", width=width, height=height)


def write_pdf(path: Path, rng: random.Random) -> None:
    with pymupdf.open() as document:
        for number in range(1, PDF_PAGES + 1):
            page = document.new_page()
            page.insert_text((50, 60), f"Bench page {number}", fontsize=18)
            for line in range(40):
                page.insert_text((50, 100 + line * 15), sentence(rng, 11), fontsize=10)
            for bar in range(12):
                top = 780 - (bar * 7 + number * 3) % 60
                page.draw_rect(
                    (60 + bar * 40, top, 90 + bar * 40, 790), fill=(0, 0.4, 0.7)
                )
        document.set_toc([[1, f"Section {i}", i] for i in range(1, PDF_PAGES + 1, 4)])
        document.save(path, no_new_id=True)


def write_scans(path: Path, rng: random.Random) -> None:
    """An image-heavy PDF: every page is one noisy scan, so rasterising it is real work."""
    width, height = SCAN_SIZE
    paper = bytes(236 + value % 20 for value in range(256))
    noise = rng.randbytes(width * height * 3).translate(paper)
    with pymupdf.open() as document:
        for number in range(1, PDF_PAGES + 1):
            shift = number * 3 * 997
            pixels = noise[shift:] + noise[:shift]
            scan = pymupdf.Pixmap(pymupdf.csRGB, width, height, pixels, False)
            page = document.new_page()
            page.insert_image(page.rect, stream=scan.tobytes("jpg", jpg_quality=80))
            page.insert_text((50, 60), f"Scanned page {number}", fontsize=18)
        document.save(path, no_new_id=True)


def assessment() -> list[Entry]:
    """What leaves a lesson past its probe, so the next message is taught."""
    strands = [{"strand": "Slope", "assessment": "Understands two points."}]
    return [
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_call_id="assessment",
                    tool_name="probe_done",
                    arguments={"assessment": {"strands": strands}},
                )
            ]
        ),
        ToolResultEntry(
            tool_call_id="assessment",
            tool_name="probe_done",
            text="Assessment recorded.",
            details={"ok": True},
        ),
        MarkerEntry(marker_type="probe-handoff", content=""),
    ]


def plan_entries() -> list[Entry]:
    nodes = [{"id": f"step-{i}", "title": f"Idea number {i}"} for i in range(1, 10)]
    edges = [{"from": f"step-{i}", "to": f"step-{i + 1}"} for i in range(1, 9)]
    edges += [{"from": "step-2", "to": "step-6"}, {"from": "step-4", "to": "step-9"}]
    tree = {"nodes": nodes, "edges": edges}
    return [
        AssistantEntry(
            parts=[
                ToolCallPart(tool_call_id="plan", tool_name="plan_init", arguments={})
            ]
        ),
        ToolResultEntry(
            tool_call_id="plan",
            tool_name="plan_init",
            text="Plan saved.",
            details={"ok": True, "tree": tree},
        ),
        MarkerEntry(
            marker_type="plan-block",
            content="",
            details={"planCallId": "plan", "block": {"kind": "full", **tree}},
        ),
    ]


def demo_entries(html: str) -> list[Entry]:
    result = {"title": DEMO_TITLE, "html": html, "tested": True, "notes": None}
    return [
        MarkerEntry(
            marker_type="subagent-steer",
            content="The demo is built.",
            details={"job_id": "bench-demo", "kind": "demo", "result": result},
        )
    ]


def long_lesson(rng: random.Random, images: list[UserImage]) -> list[Entry]:
    entries = assessment() + plan_entries()
    for turn in range(1, EXCHANGES + 1):
        attached = [images[turn // 20 - 1]] if turn % 20 == 0 else []
        entries.append(UserEntry(text=sentence(rng), images=attached))
        entries.append(AssistantEntry(parts=[TextPart(text=lesson_text(rng, turn))]))
        if turn == EXCHANGES - 3:
            entries += demo_entries(demo_html())
    entries.append(UserEntry(text="Where did we land?"))
    entries.append(AssistantEntry(parts=[TextPart(text="LONG-LESSON-END")]))
    return entries


def graph_data(
    rng: random.Random, sessions: list[str]
) -> tuple[list[GraphNode], list[GraphChain], dict[str, Position]]:
    """Session clusters on a grid with mostly within-cluster chains, already laid out."""
    nodes, chains, positions = [], [], {}
    columns = math.ceil(math.sqrt(GRAPH_CLUSTERS))
    for cluster in range(GRAPH_CLUSTERS):
        session = sessions[cluster % len(sessions)]
        provenance = [ProvenancePoint(session_id=session)]
        ids = [f"n_{cluster}_{i}" for i in range(GRAPH_PER_CLUSTER)]
        for i, node_id in enumerate(ids):
            nodes.append(
                GraphNode(
                    id=node_id,
                    name=f"Concept {cluster}.{i} {rng.choice(WORDS)}",
                    statement=sentence(rng),
                    provenance=provenance,
                )
            )
            angle, radius = rng.random() * math.tau, 190 * math.sqrt(rng.random())
            positions[node_id] = Position(
                x=(cluster % columns) * 520 + radius * math.cos(angle),
                y=(cluster // columns) * 520 + radius * math.sin(angle),
            )
        for i in range(1, len(ids)):
            chains.append(
                GraphChain(
                    id=f"arg_{cluster}_{i}",
                    premises=[ids[rng.randrange(i)]],
                    conclusion=ids[i],
                    provenance=provenance,
                )
            )
    return nodes, chains, positions


async def _seed(data_dir: Path, workspace: Path, demos: int) -> dict:
    rng = random.Random(7)
    documents, project = workspace / "documents", workspace / "project"
    scans = workspace / "scans"
    for directory in (documents, project, scans):
        directory.mkdir()
    write_pdf(documents / PDF_NAME, rng)
    write_scans(scans / SCANS_NAME, random.Random(11))
    (data_dir / "notes").mkdir()
    (data_dir / "notes" / NOTE_NAME).write_text("# Study notes\n\nSlopes and rates.\n")
    images = [write_image(data_dir, i) for i in range(EXCHANGES // 20)]
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        sessions = SessionsStore(database)
        entries = EntriesStore(database)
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

        async def session(
            title: str, history: list[Entry], kind: SessionKind = "teach"
        ) -> str:
            created = await sessions.create(title, kind=kind)
            for offset, entry in enumerate(history):
                entry.created_at = EPOCH + timedelta(seconds=offset)
            if history:
                await entries.append(created.id, history)
            return created.id

        long_id = await session("Bench long lesson", long_lesson(rng, images))
        await SessionFilesStore(database).save_attachments(
            long_id, [AttachedPath(path=str(scans), kind="folder")]
        )
        chats = []
        for n in range(CHATS):
            history: list[Entry] = []
            for turn in range(5):
                history.append(UserEntry(text=sentence(rng)))
                history.append(
                    AssistantEntry(parts=[TextPart(text=lesson_text(rng, turn + 1))])
                )
            history.append(AssistantEntry(parts=[TextPart(text=f"CHAT-END-{n}")]))
            chats.append(
                {
                    "id": await session(f"Bench chat {n}", history),
                    "marker": f"CHAT-END-{n}",
                }
            )
        files_id = await session(
            "Bench files", [AssistantEntry(parts=[TextPart(text="FILES-END")])]
        )
        await SessionFilesStore(database).save_attachments(
            files_id, [AttachedPath(path=str(documents), kind="folder")]
        )
        code_id = await session("Bench terminal", [], kind="code")
        async with database.transaction() as connection:
            await CodeSessionsStore(database).create(connection, code_id, str(project))
        study_id = await session("Bench study", long_lesson(random.Random(13), images))
        await SessionFilesStore(database).save_attachments(
            study_id,
            [
                AttachedPath(path=str(documents), kind="folder"),
                AttachedPath(path=str(scans), kind="folder"),
            ],
        )
        demo_ids = [
            await session(f"Bench demo {n}", assessment()) for n in range(demos)
        ]
        card_id = await session(
            "Bench demo card", assessment() + demo_entries(demo_html())
        )
        nodes, chains, positions = graph_data(rng, [c["id"] for c in chats])
        async with GraphStore(database).transaction() as ledger:
            ledger.nodes.extend(nodes)
            ledger.chains.extend(chains)
            ledger.positions.update(positions)
    lesson = {"id": long_id, "marker": "LONG-LESSON-END", "content": LESSON_CONTENT}
    return {
        "long": lesson,
        "reader": lesson,
        "chats": chats,
        "files": {
            "id": files_id,
            "marker": "FILES-END",
            "folders": [{"name": documents.name, "next": PDF_NAME}],
            "pdf": PDF_NAME,
            "pages": PDF_PAGES,
            "selectable": True,
        },
        "code": {"id": code_id},
        "demo": {"id": card_id},
        "study": {"id": study_id, "marker": "LONG-LESSON-END"},
        "note": str(data_dir / "notes" / NOTE_NAME),
        "demos": [{"id": demo_id} for demo_id in demo_ids],
        "scans": str(scans / SCANS_NAME),
        "counts": {
            "long_lesson_entries": 2 * EXCHANGES + 9,
            "graph_nodes": len(nodes),
            "graph_chains": len(chains),
            "pdf_pages": PDF_PAGES,
            "scans_pages": PDF_PAGES,
            "scans_bytes": (scans / SCANS_NAME).stat().st_size,
        },
    }


def seed(data_dir: Path, workspace: Path, cycles: int) -> dict:
    return asyncio.run(_seed(data_dir, workspace, cycles))


def stream_text(cycle: int | str) -> str:
    """The marker repeats between blocks: the thread follows the stream past its first line."""
    rng = random.Random(f"stream {cycle}")
    marker = f"\n\nSTREAM-{cycle} continues.\n\n"
    body = marker.join(lesson_text(rng, turn) for turn in range(1, 7))
    return f"STREAM-{cycle} begins.\n\n{body}\n\nSTREAM-END-{cycle}"


def pdf_reader_replies() -> list[dict]:
    """The PDF reader's tool calls: every page is extracted and rendered by the app's own code."""
    pages = [
        f"{first}-{min(first + RENDER_BATCH - 1, PDF_PAGES)}"
        for first in range(1, PDF_PAGES + 1, RENDER_BATCH)
    ]
    calls = [
        ("pdf_info", {}),
        ("pdf_extract", {"pages": "all"}),
        *(("pdf_render", {"pages": spec, "dpi": RENDER_DPI}) for spec in pages),
    ]
    return [
        {"role": "pdfReader", "tool_calls": [{"name": name, "arguments": arguments}]}
        for name, arguments in calls
    ]


def pdf_dispatch(call_id: str, scans: str) -> dict:
    arguments = {"path": scans, "question": "What do the scanned pages show?"}
    call = {"name": "pdf", "id": call_id, "arguments": arguments}
    return {"role": "teacher", "text": "I will have it read.", "tool_calls": [call]}


def reader_script(cycle: int, scans: str) -> list[dict]:
    """A turn that hands the scans to the PDF reader, then the wake turn with its result."""
    return [
        pdf_dispatch(f"pdf-{cycle}", scans),
        {"role": "teacher", "text": "Meanwhile, picture a slope."},
        {"role": "teacher", "text": f"PDF-DONE-{cycle}: the scans are read."},
        *pdf_reader_replies(),
        {"role": "pdfReader", "text": "Scanned slopes (p. 1).\nPages consulted: 1"},
    ]


def demo_replies(cycle: int, html: str) -> list[dict]:
    """A teacher turn that asks for a demo, and the builder that writes and runs it."""
    arguments = {"title": DEMO_TITLE, "brief": "A secant slope demo."}
    return [
        {
            "role": "teacher",
            "text": "I will build something you can play with.",
            "tool_calls": [
                {"name": "demo", "id": f"demo-{cycle}", "arguments": arguments}
            ],
        },
        {"role": "teacher", "text": "While it builds, picture two points."},
        {"role": "teacher", "text": f"The demo is ready, run {cycle}."},
        {
            "role": "demoBuilder",
            "tool_calls": [{"name": "write_demo", "arguments": {"html": html}}],
        },
        {
            "role": "demoBuilder",
            "tool_calls": [{"name": "run_demo", "arguments": {}}],
        },
        {"role": "demoBuilder", "text": "Slide x2 toward 1."},
    ]


def model_script(cycles: int, scans: str = "", demo_build: bool = False) -> list[dict]:
    """Replies are consumed per role in order: per cycle an answer, a demo build and a PDF read."""
    replies: list[dict] = [{"role": "bench-title", "title": "Bench demo", "text": ""}]
    html = demo_html() if demo_build else ""
    for cycle in range(cycles):
        replies.append(
            {
                "role": "teacher",
                "text": stream_text(cycle),
                "chunks": STREAM_CHUNKS,
                "delay_ms": STREAM_DELAY_MS,
            }
        )
        if demo_build:
            replies += demo_replies(cycle, html)
        replies += reader_script(cycle, scans)
    return replies
