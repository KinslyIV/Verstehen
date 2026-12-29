"""The study session: features overlap as they do for a learner; each action is also done alone."""

import http.client
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from bench.page import StepFailed, js
from bench.scenarios import (
    DEMO_RAN,
    GRAPH_MOUNTED,
    PDF_PAINTED,
    PDF_WHEEL,
    THREAD,
    THREAD_SELECTOR,
    Scenarios,
    gone,
    link,
    text_shown,
    visible,
    when,
)
from bench.seed import (
    NOTE_NAME,
    pdf_dispatch,
    pdf_reader_replies,
    stream_text,
)

LESSON_INPUT = '[aria-label="Lesson"] [role="textbox"][aria-placeholder]'
SIDE_THREAD = '[data-testid="side-thread"]'
SIDE_INPUT = '[data-testid="side-thread-input"]'
NOTE_EDITOR = '[data-testid="note-editor"] .ProseMirror'
PDF_SCROLLER_SELECTOR = '[data-testid="pdf-scroller"]'
DOCK = '[data-testid="question-dock"]'
PDF_CARD = '[data-testid="pdf-complete-badge"]'
CARDS = f"document.querySelectorAll({js(PDF_CARD)}).length"
# The composer's Stop button: the working indicator is hidden while reply text streams.
STREAMING = (
    '!!document.querySelector(\'[aria-label="Lesson"] button[aria-label="Stop"]\')'
)
# Long enough to still be streaming while the learner scrolls, selects or asks on the side.
REPLY_CHUNKS, REPLY_DELAY_MS = 1500, 30
SIDE_CHUNKS, SIDE_DELAY_MS = 60, 40
# Added to the real extraction and rendering, so the job outlasts the note on a fast machine.
JOB_EXTRA_MS = 60_000
SCROLL_STEPS = 10
QUIET_ROUND_SECONDS = 5
NOTE_TEXT = (
    "The secant line joins two points of a curve and its slope is the average rate of change "
    "between them. As the second point slides toward the first, the secant turns into the "
    "tangent, and the average rate becomes the instantaneous one. That limit is the derivative. "
    "What I still find hard is why the limit can exist when the difference quotient itself has "
    "no value at zero. Ask the tutor about that next time."
)


def study_script(repeats: int, scans: str) -> list[dict]:
    """Replies in the order the steps run; each role consumes its own in turn."""

    def reply(tag: str) -> dict:
        return {
            "role": "teacher",
            "text": stream_text(tag),
            "chunks": REPLY_CHUNKS,
            "delay_ms": REPLY_DELAY_MS,
        }

    def side(tag: str) -> dict:
        text = f"SIDE-{tag} starts. " + "It means at one single moment. " * 12
        return {
            "role": "sideQuestion",
            "text": f"{text}SIDE-{tag}-END",
            "chunks": SIDE_CHUNKS,
            "delay_ms": SIDE_DELAY_MS,
        }

    def job(tag: str, woken: dict) -> list[dict]:
        answer = {
            "role": "pdfReader",
            "text": "Scanned slopes (p. 1).\nPages consulted: 1",
            "delay_ms": JOB_EXTRA_MS,
        }
        return [
            pdf_dispatch(f"pdf-{tag}", scans),
            {"role": "teacher", "text": f"MEANWHILE-{tag}: picture a slope."},
            woken,
            *pdf_reader_replies(),
            answer,
        ]

    question = {
        "question": "Which slope should we explore first?",
        "options": [
            {"label": "Horizontal line", "description": "Slope zero"},
            {"label": "Rising line", "description": "Positive slope"},
        ],
    }
    replies: list[dict] = [{"role": "bench-title", "title": "Bench study", "text": ""}]
    replies += [reply("base"), side("base")]
    replies += job(
        "base", {"role": "teacher", "text": "PDF-DONE-base: the scans are read."}
    )
    for number in range(repeats):
        asks = {
            "role": "teacher",
            "tool_calls": [
                {
                    "name": "ask_user_question",
                    "id": f"slope-{number}",
                    "arguments": question,
                }
            ],
        }
        replies += [reply(f"{number}a"), reply(f"{number}b"), side(str(number))]
        replies += job(str(number), asks)
        replies.append(
            {"role": "teacher", "text": f"ANSWERED-{number}: start with the flat one."}
        )
    return replies


class Probe:
    """Ask the backend for its health every half second and record how long it takes."""

    def __init__(self, port: int, cookie: str, origin: float) -> None:
        self.port = port
        self.cookie = cookie
        self.origin = origin
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(15)

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            started = time.monotonic()
            status = 0
            try:
                connection.request(
                    "GET", "/api/health", headers={"Cookie": self.cookie}
                )
                response = connection.getresponse()
                response.read()
                status = response.status
            except OSError, http.client.HTTPException:
                pass
            finally:
                connection.close()
            ms = (time.monotonic() - started) * 1000
            self.samples.append(
                {
                    "t": round(started - self.origin, 3),
                    "ms": round(ms, 1),
                    "status": status,
                }
            )


class Study(Scenarios):
    """One long lesson with a PDF, a note, a side chat and a background job."""

    def alone(self) -> None:
        """Every action on its own, the baseline its overlapped form is compared with."""
        for name, step in (
            ("open", self.open_study),
            ("pdf", self.scroll_and_select),
            ("note", lambda: self.write_note("base")),
            ("reply", lambda: self.reply("base")),
            ("side", lambda: self.ask_side("base")),
            ("job", lambda: self.pdf_job("base", "PDF-DONE-base")),
            ("demo", self.open_demo),
            ("tabs", self.switch_tabs),
        ):
            with self.step(f"alone-{name}", 0):
                step()
        self.close_pdf()

    def close_pdf(self) -> None:
        """Between blocks, so the next one opens the document again."""
        self.tab("Files")
        self.page.click(f'[aria-label="Close {self.manifest["files"]["pdf"]}"]')
        self.page.wait_for(gone('[data-testid="pdf-viewer"]'), "PDF closed")

    def together(self, number: int, quiet: float) -> None:
        for name, step in (
            ("open", self.open_study),
            (
                "reply+pdf",
                lambda: self.reply(f"{number}a", during=self.scroll_and_select),
            ),
            ("reply+side", lambda: self.reply_beside_side(number)),
            (
                "job+note",
                lambda: self.pdf_job(
                    str(number), None, during=lambda: self.write_note(str(number))
                ),
            ),
            ("answer", lambda: self.answer(number)),
            ("demo", self.open_demo),
            ("tabs", self.switch_tabs),
            ("quiet", lambda: self.work_quietly(number, quiet)),
        ):
            with self.step(f"study-{name}", number):
                step()
        self.close_pdf()

    @contextmanager
    def step(self, name: str, number: int) -> Iterator[None]:
        with self.record.phase(name, number), self.record.frames("step"):
            yield

    def tab(self, name: str) -> None:
        if not self.panel_open():
            self.page.click('button[aria-label="Toggle right panel"]')
        self.page.click('[role="tab"]', name)

    def open_study(self) -> None:
        """Open the lesson from another session; its marker is the thread's latest text."""
        study = self.manifest["study"]
        if self.page.evaluate(f"location.pathname === '/session/{study['id']}'"):
            self.leave()
        self.open_session(study, "study lesson", "lesson_open_ms")
        self.turn_ended()
        # About half the window each, as a learner would read and follow the lesson.
        self.open_pdf(self.manifest["files"], width=500, drag=170)

    def scroll_pdf_steps(self, steps: int, direction: int) -> None:
        box = self.page.point(PDF_SCROLLER_SELECTOR)
        for _ in range(steps):
            self.page.wheel(box["x"], box["y"], PDF_WHEEL * direction)
            self.page.sleep(0.05)

    def scroll_and_select(self) -> None:
        self.tab("Files")
        self.page.wait_for(PDF_PAINTED, "the PDF painted")
        self.page.evaluate("getSelection().removeAllRanges()")
        self.scroll_pdf_steps(SCROLL_STEPS, 1)
        self.scroll_pdf_steps(SCROLL_STEPS // 2, -1)
        self.select_pdf_text()

    def turn_ended(self) -> None:
        self.page.wait_for(f"!{STREAMING}", "the turn ended", 180)
        super().turn_ended()

    def to_latest(self) -> None:
        """After a long reply the thread stays near its top, so press the app's arrow."""
        arrow = 'button[data-direction="end"][data-active="true"]'
        if self.page.evaluate(visible(arrow)):
            self.page.click(arrow)
            # No wait for it to hide: a streaming reply brings it straight back.
            self.page.sleep(0.5)

    def compose(self, text: str) -> None:
        self.page.click(LESSON_INPUT)
        self.page.type(text)

    def send(self) -> None:
        self.page.click("button", "Send")

    def reply(
        self, tag: str, during: Callable[[], None] | None = None, timed: bool = True
    ) -> None:
        """The teacher streams a reply, with `during` done while it is still streaming.
        A second long reply can start below the fold, so `timed=False` presses the arrow.
        """
        # The marker repeats through the reply: the thread scrolls past its first line.
        start, end = f"STREAM-{tag} ", f"STREAM-END-{tag}"
        self.to_latest()
        self.compose(f"Explain the secant slope once more, {tag}.")
        with self.record.updates("reply_stream", THREAD_SELECTOR):
            began = time.monotonic()
            if timed:
                ms = self.page.timed(text_shown(start), self.send, "first reply text")
                self.record.timing("reply_first_text_ms", ms)
            else:
                self.send()
                self.page.until_text(THREAD_SELECTOR, start, 60)
                # The app can move the view back a few seconds after the send.
                self.page.sleep(3)
                self.to_latest()
            if during:
                during()
                if not self.page.evaluate(STREAMING):
                    raise StepFailed("the reply ended before the overlapping actions")
            self.page.until_text(THREAD_SELECTOR, end, 180)
        self.record.timing("reply_done_ms", (time.monotonic() - began) * 1000)
        self.turn_ended()
        self.manifest["study"]["marker"] = end

    def open_side_on_last_reply(self) -> None:
        """Done before sending: the panel offers no input until the new reply's first step is
        stored, and the view cannot be scrolled to the button while that reply streams.
        """
        self.to_latest()
        button = '[data-testid="side-conversation-button"]'
        segment = self.page.evaluate(
            f"[...document.querySelectorAll({js(button)})].at(-1)?.dataset.sideSegmentId"
        )
        self.page.click(f'{button}[data-side-segment-id="{segment}"]')
        self.page.wait_for(visible(SIDE_INPUT), "the side chat input", 10)

    def reply_beside_side(self, number: int) -> None:
        self.open_side_on_last_reply()
        self.reply(
            f"{number}b",
            during=lambda: self.ask_side(str(number), streaming=True),
            timed=False,
        )

    def ask_side(self, tag: str, streaming: bool = False) -> None:
        asked = time.monotonic()
        # While the teacher streams, the panel is already open on the last reply's chat.
        if not streaming:
            self.tab("Side chat")
        self.page.click(SIDE_INPUT)
        self.page.type(f"What does instantaneous mean, {tag}?")
        self.record.timing("side_ask_ms", (time.monotonic() - asked) * 1000)
        with self.record.updates("side_stream", SIDE_THREAD):
            ms = self.page.timed(
                f"{{root: {js(SIDE_THREAD)}, text: {js(f'SIDE-{tag} starts.')}}}",
                lambda: self.page.press("Enter"),
                "first side answer text",
            )
            began = time.monotonic() - ms / 1000
            if streaming and not self.page.evaluate(STREAMING):
                raise StepFailed("the teacher had stopped when the side answer started")
            self.page.until_text(SIDE_THREAD, f"SIDE-{tag}-END", 120)
        self.record.timing("side_first_text_ms", ms)
        self.record.timing("side_done_ms", (time.monotonic() - began) * 1000)

    def write_note(self, tag: str) -> None:
        """Type a paragraph into the open note and check it reached the file."""
        self.tab("Notes")
        if not self.page.evaluate(visible(NOTE_EDITOR)):
            if not self.page.evaluate(visible('[data-testid="notes-tree"] button')):
                self.page.click('[aria-label="Toggle notes folders"]')
            self.page.click('[data-testid="notes-tree"] button', NOTE_NAME)
        self.page.click(NOTE_EDITOR)
        self.page.press("Enter")
        text = f"Note {tag}. {NOTE_TEXT}"
        self.page.type(text)
        self.saved(text, "note_save_ms")

    def saved(self, text: str, timing: str) -> None:
        path = Path(self.manifest["note"])
        started = time.monotonic()
        while text not in path.read_text():
            if time.monotonic() - started > 30:
                raise StepFailed("the note was not saved within 30 s")
            time.sleep(0.05)
        self.record.timing(timing, (time.monotonic() - started) * 1000)
        self.page.wait_for(
            "document.querySelector('[data-testid=\"note-save-status\"]')?.textContent.trim()"
            " === 'Saved'",
            "the note shows Saved",
        )

    def pdf_job(
        self, tag: str, woken: str | None, during: Callable[[], None] | None = None
    ) -> None:
        """A background PDF job; its wake turn says `woken`, or asks a question."""
        study = self.manifest["study"]
        cards = self.page.evaluate(CARDS)
        self.to_latest()
        self.compose(f"Please read the scanned pages, {tag}.")
        self.send()
        started = time.monotonic()
        self.page.until_text(THREAD_SELECTOR, f"MEANWHILE-{tag}", 60)

        def status() -> str | None:
            return self.server.job_status(study["id"], f"pdf-{tag}")

        if during:
            during()
            if status() != "running":
                raise StepFailed("the PDF job ended before the note was written")
        while (found := status()) in (None, "running"):
            if time.monotonic() - started > 300:
                raise StepFailed("the PDF job did not finish in 300 s")
            time.sleep(0.1)
        if found != "done":
            raise StepFailed(f"the PDF job ended as {found}")
        self.record.timing("pdf_job_ms", (time.monotonic() - started) * 1000)
        self.page.wait_for(f"{CARDS} === {cards} + 1", "the job's result card", 60)
        if woken:
            self.page.until_text(THREAD_SELECTOR, woken, 60)
            self.turn_ended()
            study["marker"] = woken
        else:
            self.page.wait_for(visible(f"{DOCK} [role='radio']"), "the question", 60)

    def card_on_screen(self) -> None:
        shown = f"""(() => {{
  const card = [...document.querySelectorAll({js(PDF_CARD)})].at(-1);
  card.scrollIntoView({{block: 'nearest'}});
  const box = card.getBoundingClientRect(), view = {THREAD}.getBoundingClientRect();
  return box.height > 0 && box.bottom > view.top && box.top < view.bottom;
}})()"""
        if not self.page.evaluate(shown):
            raise StepFailed("the finished job's result card is not on screen")

    def answer(self, number: int) -> None:
        self.to_latest()
        self.card_on_screen()
        self.page.click(f"{DOCK} [role='radio']")
        ms = self.page.timed(
            text_shown(f"ANSWERED-{number}"),
            lambda: self.page.click(f"{DOCK} button", "Submit answer"),
            "the teacher's reaction",
        )
        self.record.timing("answer_reply_ms", ms)
        self.turn_ended()
        self.manifest["study"]["marker"] = f"ANSWERED-{number}"

    def open_demo(self) -> None:
        """Zoom the lesson's demo card, give it the keyboard and close it again."""
        self.page.point('[data-testid="demo-card"]')
        self.page.wait_for(DEMO_RAN, "the demo ran")
        ms = self.page.timed(
            when("!!document.querySelector('[data-testid=\"demo-spacer\"]')"),
            lambda: self.page.click('[data-testid="demo-zoom"]'),
            "demo zoomed",
        )
        self.record.timing("demo_zoom_ms", ms)
        self.page.sleep(0.5)
        self.page.click('[data-testid="demo-iframe"]')
        self.page.sleep(0.3)
        self.page.press("Escape")
        self.page.wait_for(gone('[data-testid="demo-spacer"]'), "demo closed", 10)
        self.to_latest()

    def switch_tabs(self) -> None:
        self.tab("Side chat")
        for name, ready, timing in (
            (
                "Files",
                f"{visible(PDF_SCROLLER_SELECTOR)} && {PDF_PAINTED}",
                "tab_files_ms",
            ),
            ("Notes", visible(NOTE_EDITOR), "tab_notes_ms"),
            ("Side chat", visible(SIDE_THREAD), "tab_side_ms"),
        ):
            ms = self.page.timed(
                when(ready),
                lambda: self.page.click('[role="tab"]', name),
                f"the {name} tab",
            )
            self.record.timing(timing, ms)
        ms = self.page.timed(
            when(GRAPH_MOUNTED), lambda: self.page.click('a[href="/graph"]'), "graph"
        )
        self.record.timing("graph_open_ms", ms)
        self.page.sleep(1)
        study = self.manifest["study"]
        back = (
            f"location.pathname === '/session/{study['id']}' && {visible(LESSON_INPUT)}"
        )
        ms = self.page.timed(
            when(back),
            lambda: self.page.click(link(study["id"])),
            "back to the lesson",
        )
        self.record.timing("lesson_return_ms", ms)

    def work_quietly(self, number: int, seconds: float) -> None:
        """After the agent has finished: read the PDF and add to the note, a fixed amount."""
        written = ""
        for round_number in range(max(1, round(seconds / QUIET_ROUND_SECONDS))):
            self.tab("Files")
            self.page.wait_for(PDF_PAINTED, "the PDF painted")
            self.scroll_pdf_steps(4, 1 if round_number % 2 == 0 else -1)
            self.tab("Notes")
            self.page.click(NOTE_EDITOR)
            text = f" Quiet {number} part {round_number}."
            self.page.type(text)
            written = text.strip()
            self.page.sleep(3)
        self.saved(written, "quiet_save_ms")
