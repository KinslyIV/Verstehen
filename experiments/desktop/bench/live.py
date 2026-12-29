"""One pass of a few real model turns through the app. Never part of a comparison.
Saves numbers only: no transcripts, logs, screenshots or command lines that could hold them.
"""

import asyncio
import base64
import http.client
import json
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from bench import stats
from bench.cdp import CDPError
from bench.environment import facts
from bench.launcher import App, app_environment, free_port, load_variant
from bench.page import Page, StepFailed
from bench.run import INTERACTIVE, wait_for_start, write_json
from bench.sampler import Sampler
from bench.scenarios import DEMO_CARD, link, visible
from bench.seed import assessment
from bench.study import DOCK, LESSON_INPUT, PDF_CARD, SIDE_INPUT, STREAMING
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import EntriesStore
from verstehen.store.jobs import JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.usage import UsageStore

# Provider kind → the model wanted, matched against the app's own catalog.
PROVIDERS = {
    "claude_code": "haiku",
    "antigravity": "helium",
    "codex": "gpt-6-luna",
}
# Codex signs in inside the data directory, so this one is kept between runs.
CODEX_DATA_DIR = Path.home() / "bench-artifacts" / "live-codex"
PDF = Path(__file__).parent / "fixtures" / "live.pdf"
STEP_SECONDS = 300
IDLE_AFTER_SECONDS = 30
SIDE_ANSWERED = (
    "!!document.querySelector('[data-testid=\"side-helper-message\"]') && "
    "!document.querySelector('[data-testid=\"side-streaming-answer\"]')"
)
ANSWERED = "!!document.querySelector('[data-testid=\"answered-card\"]')"


def redact(text: str) -> str:
    """Error text from a provider may name an account or carry a token."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", text)
    return re.sub(r"[A-Za-z0-9_\-.]{32,}", "<long>", text)[:200]


async def seed_session(data_dir: Path, documents: Path) -> str:
    """One lesson past its probe with the PDF attached; a kept data directory is only added to."""
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        session = await SessionsStore(database).create("Live check", kind="teach")
        await EntriesStore(database).append(session.id, assessment())
        await SessionFilesStore(database).save_attachments(
            session.id, [AttachedPath(path=str(documents), kind="folder")]
        )
        await SettingsStore(database).set(
            "graph",
            {"enabled": False, "rendering": True, "extraction_chunk_tokens": 10**8},
        )
        return session.id


def api(port: int, cookie: str, method: str, path: str, body: object = None) -> object:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    try:
        headers = {"Cookie": cookie, "Content-Type": "application/json"}
        payload = None if body is None else json.dumps(body)
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = response.read()
        if response.status >= 300:
            detail = redact(data.decode(errors="replace"))
            raise StepFailed(f"{method} {path} answered {response.status}: {detail}")
        return json.loads(data) if data else None
    finally:
        connection.close()


def choose_model(catalog: dict, kind: str, wanted: str) -> tuple[dict | None, str]:
    """(the model pick, why not): only through the app's own account state."""
    entry = next((a for a in catalog["accounts"] if a["account"]["kind"] == kind), None)
    if entry is None:
        return None, "the app shows no such account"
    account = entry["account"]
    if account["state"] not in ("ready", "tested", "untested"):
        reason = redact(account.get("reason") or "")
        return None, f"not signed in ({account['state']}: {reason})"
    found = [m for m in entry["models"] if wanted in f"{m['id']} {m['name']}".lower()]
    if not found:
        names = ", ".join(m["id"] for m in entry["models"])[:300]
        return None, f"no model matches {wanted}; the account lists: {names or 'none'}"
    model = min(found, key=lambda m: "low" not in f"{m['id']} {m['name']}".lower())
    level = "low" if "low" in model["thinking_levels"] else None
    return {
        "account": account["id"],
        "model": model["id"],
        "thinking_level": level,
    }, ""


def save_screenshot(page: Page, path: Path) -> None:
    shot = page.cdp.call("Page.captureScreenshot", {"format": "png"})
    path.write_bytes(base64.b64decode(shot["data"]))


class LiveLesson:
    """The learner's side of the live pass: three messages, one answer, one side question."""

    def __init__(self, page: Page, data_dir: Path, session_id: str, pdf: Path) -> None:
        self.page = page
        self.data_dir = data_dir
        self.session_id = session_id
        self.pdf = pdf
        self.jobs: list[dict] = []

    def send(self, text: str) -> None:
        self.page.click(LESSON_INPUT)
        self.page.type(text)
        self.page.click("button", "Send")

    def turn_done(self) -> None:
        """No turn in flight for five seconds, so wake turns are over too."""
        quiet, deadline = 0, time.monotonic() + STEP_SECONDS
        while quiet < 10:
            if time.monotonic() > deadline:
                raise StepFailed("the turn did not end")
            quiet = 0 if self.page.evaluate(STREAMING) else quiet + 1
            time.sleep(0.5)

    def question(self) -> None:
        self.send(
            "Ask me exactly one multiple-choice question about the slope of a line. "
            "After I answer, reply with one short sentence and ask nothing else."
        )
        self.page.wait_for(STREAMING, "the turn started", 30)
        control = (
            f"{DOCK} [role='radio'], {DOCK} [role='checkbox'], "
            f"{DOCK} [aria-label='Your answer']"
        )
        # A check in the teach phase starts closed behind this button.
        reveal = '[data-testid="teach-check-reveal"]'
        shown = visible(f"{control}, {reveal}")
        self.page.wait_for(shown, "a question from the teacher", 180)
        if self.page.evaluate(visible(reveal)):
            self.page.click(reveal)
            self.page.wait_for(visible(control), "the opened question", 30)

    def write(self, label: str, text: str) -> None:
        field = f"{DOCK} [aria-label='{label}']"
        if self.page.evaluate(visible(field)):
            self.page.click(field)
            self.page.type(text)

    def answer(self) -> None:
        option = f"{DOCK} [role='radio'], {DOCK} [role='checkbox']"
        if self.page.evaluate(visible(option)):
            self.page.click(option)
            if self.page.evaluate(visible(f"{DOCK} [aria-label='Confidence']")):
                self.page.press("ArrowLeft")
            self.write("Your thinking", "I compared rise and run.")
        else:
            self.write("Your answer", "The rise divided by the run.")
        self.page.click(f"{DOCK} button", "Submit answer")
        self.page.wait_for(ANSWERED, "the answered card", 60)
        self.turn_done()

    def side_question(self) -> None:
        if not self.page.evaluate(visible(SIDE_INPUT)):
            # The app may have opened the panel by itself, and the toggle would close it.
            toggle = 'button[aria-label="Toggle right panel"]'
            if self.page.evaluate(f"!{visible(toggle + '[aria-expanded=true]')}"):
                self.page.click(toggle)
            self.page.click('[role="tab"]', "Side chat")
        self.page.click(SIDE_INPUT)
        self.page.type("In one sentence, what does a negative slope mean?")
        self.page.press("Enter")
        self.page.wait_for(SIDE_ANSWERED, "the side answer", 180)

    def read_jobs(self) -> list:
        async def read() -> list:
            async with open_database(self.data_dir / DATABASE_FILE) as database:
                return await JobsStore(database).list(self.session_id)

        return asyncio.run(read())

    def dispatch_jobs(self) -> None:
        """One turn that asks for both jobs, then waits for them and their delivery."""
        if self.page.evaluate(visible(DOCK)):
            raise StepFailed("a second question blocks the composer")
        # Both reader tools are wanted: the text, and one page as an image.
        self.send(
            "Do both of these now without asking me anything: use the pdf tool on "
            f"{self.pdf} to quote its main claim from the text, and to render the page "
            "with its first figure or formula and describe what that page shows; and "
            "use the demo tool to make a very small interactive demo of y = x squared "
            "with one slider. Then reply with one short sentence."
        )
        started = time.monotonic()
        done: dict[str, float] = {}
        tools: dict[str, set[str]] = {}
        while True:
            jobs = self.read_jobs()
            for job in jobs:
                # Tool names only: the rest of the activity line is not kept.
                if found := re.match(r"(pdf_[a-z]+)\b", job.activity):
                    tools.setdefault(job.kind, set()).add(found[1])
                if job.status != "running":
                    done.setdefault(job.kind, time.monotonic() - started)
            kinds = {job.kind for job in jobs}
            running = [job for job in jobs if job.status == "running"]
            if {"pdf", "demo"} <= kinds and not running:
                break
            if time.monotonic() - started > STEP_SECONDS:
                break
            if time.monotonic() - started > 90 and not jobs:
                raise StepFailed("the teacher dispatched no job")
            time.sleep(1)
        self.jobs = [
            {
                "kind": job.kind,
                "status": job.status,
                "seconds": round(done.get(job.kind, 0), 1),
                "tools_seen": sorted(tools.get(job.kind, ())),
                "error": redact(job.error or ""),
            }
            for job in self.read_jobs()
        ]
        self.turn_done()

    def pdf_result(self) -> None:
        self.page.wait_for(visible(PDF_CARD), "the PDF result card", 60)

    def demo_result(self) -> None:
        self.page.wait_for(visible(DEMO_CARD), "the demo card", 60)


def app_work_seconds(
    samples: list[dict], app: set[str], start: float, end: float
) -> float:
    """Time the app's own processes were computing, at most one core's worth per interval."""
    busy = 0.0
    inside = [s for s in samples if start <= s["t"] <= end]
    for before, after in zip(inside, inside[1:]):
        used = sum(
            max(0, after["cpu"][pid] - before["cpu"].get(pid, 0))
            for pid in after["cpu"]
            if pid in app
        )
        busy += min(used, after["t"] - before["t"])
    return busy


def provider_processes(
    run: dict, after_work: float, survivors: list[dict]
) -> list[dict]:
    """Every provider process seen: its peak memory, CPU and whether it outlived the work."""
    alive = {pid for s in run["samples"] if s["t"] >= after_work for pid in s["rss"]}
    left = {str(s["pid"]) for s in survivors}
    found = []
    for pid, process in run["processes"].items():
        if process["class"] != "provider":
            continue
        sizes = [
            (v[0] + v[2]) / 1024 for s in run["samples"] if (v := s["procs"].get(pid))
        ]
        cpu = [s["cpu"][pid] for s in run["samples"] if pid in s["cpu"]]
        found.append(
            {
                "pid": pid,
                "command": process["cmd"],
                "peak_mb": round(max(sizes), 1) if sizes else None,
                "cpu_s": round(cpu[-1], 2) if cpu else None,
                "alive_after_work": pid in alive,
                "survived_app_close": pid in left,
            }
        )
    return found


def short_command(command: str) -> str:
    """The executable and its subcommand only: provider arguments can carry prompts."""
    words = command.split()
    name = Path(words[0]).name if words else ""
    plain = [Path(w).name for w in words[1:3] if re.fullmatch(r"[\w./~-]{1,80}", w)]
    return " ".join([name, *plain])


def usage_by_role(data_dir: Path, session_id: str) -> dict[str, dict]:
    async def read() -> list:
        async with open_database(data_dir / DATABASE_FILE) as database:
            return await UsageStore(database).list(session_id)

    roles: dict[str, dict] = {}
    for record in asyncio.run(read()):
        totals = roles.setdefault(
            record.role, {"requests": 0, "input_tokens": 0, "output_tokens": 0}
        )
        totals["requests"] += 1
        totals["input_tokens"] += record.input_tokens
        totals["output_tokens"] += record.output_tokens
    return roles


def run_live(
    provider: str, variant_name: str, output: Path, pdf: Path = PDF, keep: bool = False
) -> dict:
    """One pass, no retries: a step that does not happen is recorded and the next one runs."""
    output.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-live-"))
    data_dir = CODEX_DATA_DIR if provider == "codex" else workspace / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    documents = workspace / "documents"
    documents.mkdir()
    shutil.copyfile(pdf, documents / pdf.name)
    session_id = asyncio.run(seed_session(data_dir, documents))
    variant = load_variant(variant_name)
    port = free_port()
    env = app_environment(variant, data_dir, None, port, workspace)
    for name in [n for n in env if n.startswith(("CLAUDE", "ANTHROPIC", "OPENAI"))]:
        env.pop(name)
    log = data_dir / "logs" / "verstehen.log"
    log_start = log.stat().st_size if log.exists() else 0
    app = App(variant, env, workspace / "app.log")
    result: dict = {
        "provider": provider,
        "variant": variant_name,
        "pdf": {"name": pdf.name, "bytes": pdf.stat().st_size},
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": facts(variant_name, env),
        "model": None,
        "skipped": None,
        "steps": [],
    }
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    page = lesson = None
    after_work = 0.0
    server_port, cookie = 0, ""

    def now() -> float:
        return round(time.monotonic() - origin, 3)

    def turn_error() -> str:
        """What the app itself says went wrong with the lesson turn."""
        try:
            session = api(server_port, cookie, "GET", f"/api/sessions/{session_id}")
        except StepFailed, OSError:
            return ""
        assert isinstance(session, dict)
        return redact(session.get("turn_error") or "")

    def step(name: str, action: Callable[[], None]) -> None:
        entry: dict = {"name": name, "start": now(), "error": None}
        try:
            action()
        except (StepFailed, CDPError) as error:
            entry["error"] = redact(str(error))
            if app_says := turn_error():
                entry["error"] += f" (app: {app_says})"
            if keep and page:
                save_screenshot(
                    page, workspace / f"failed-{name.replace(' ', '-')}.png"
                )
        entry["end"] = now()
        result["steps"].append(entry)
        print(f"  {name}: {entry['error'] or 'ok'}", flush=True)

    try:
        milestones, page, server_port = wait_for_start(app, port, log, sampler)
        page.await_page(INTERACTIVE, "the app is interactive", 90)
        result["milestones"] = milestones
        cookies = page.cdp.call(
            "Network.getCookies", {"urls": [f"http://127.0.0.1:{server_port}/"]}
        )["cookies"]
        cookie = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        api(server_port, cookie, "POST", "/api/models/refresh")
        catalog = api(server_port, cookie, "GET", "/api/models")
        assert isinstance(catalog, dict)
        pick, why = choose_model(catalog, provider, PROVIDERS[provider])
        if pick is None:
            result["skipped"] = why
        else:
            result["model"] = pick
            slots = {"strong": pick, "cheap": pick, "vision": pick}
            # PATCH keeps the other settings, so the graph stays off and adds no model calls.
            api(server_port, cookie, "PATCH", "/api/settings", {"models": slots})
            page.cdp.call("Page.reload")
            time.sleep(2)
            page.await_page(INTERACTIVE, "the app is interactive again", 90)
            page.click(link(session_id))
            page.wait_for(visible(LESSON_INPUT), "the lesson", 60)
            sampler.take("idle")
            lesson = LiveLesson(page, data_dir, session_id, documents / pdf.name)
            for name, action in (
                ("lesson turn", lesson.question),
                ("answer", lesson.answer),
                ("side question", lesson.side_question),
                ("pdf and demo jobs", lesson.dispatch_jobs),
                ("pdf card", lesson.pdf_result),
                ("demo card", lesson.demo_result),
            ):
                step(name, action)
            page.wait_for(f"!{STREAMING}", "quiet", 60)
        time.sleep(IDLE_AFTER_SECONDS)
        sampler.take("after-work")
        after_work = sampler.samples[-1]["t"]
    except Exception as error:
        result["failed"] = redact(f"{type(error).__name__}: {error}")
    finally:
        sampler.stop()
        if page:
            page.cdp.close()
        teardown = app.stop()
        result |= sampler.results()
        for process in result["processes"].values():
            process["cmd"] = short_command(process["cmd"])
        result["jobs"] = lesson.jobs if lesson else []
        result["usage"] = usage_by_role(data_dir, session_id)
        result["providers"] = provider_processes(
            result, after_work, teardown["survivors"]
        )
        result["teardown"] = {
            **teardown,
            "survivors": [
                {"pid": s["pid"], "cmd": short_command(s["cmd"])}
                for s in teardown["survivors"]
            ],
        }
        added = log.read_bytes()[log_start:] if log.exists() else b""
        result["log_errors"] = added.count(b" ERROR ")
        if keep:
            print(f"kept: {workspace} and {data_dir}", flush=True)
        else:
            shutil.rmtree(workspace, ignore_errors=True)
    app_set = stats.app_pids(result)
    for entry in result["steps"]:
        wall = entry["end"] - entry["start"]
        work = app_work_seconds(
            result["samples"], app_set, entry["start"], entry["end"]
        )
        entry["seconds"] = round(wall, 1)
        entry["app_work_s"] = round(work, 1)
        entry["provider_wait_s"] = round(max(0, wall - work), 1)
    del result["sampler"]
    write_json(
        output / "live.json",
        json.loads(json.dumps(result).replace(str(Path.home()), "~")),
    )
    (output / "report.md").write_text(render_live(result))
    return result


def render_live(run: dict) -> str:
    model = run["model"] or {}
    lines = [f"# Live: {run['provider']} on {run['variant']} · {run['started_at']}", ""]
    if run.get("failed"):
        lines.append(f"**Failed:** {run['failed']}")
    if run["skipped"]:
        lines.append(f"**Skipped:** {run['skipped']}")
    lines.append(
        f"Model `{model.get('model')}`, thinking `{model.get('thinking_level')}`."
    )
    lines += [
        "",
        "| step | result | s | app work s | provider wait s |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {s['name']} | {s['error'] or 'ok'} | {s['seconds']} | {s['app_work_s']} | {s['provider_wait_s']} |"
        for s in run["steps"]
    ]
    lines += ["", "| job | status | s | tools seen | error |", "|---|---|---|---|---|"]
    lines += [
        f"| {j['kind']} | {j['status']} | {j['seconds']} "
        f"| {', '.join(j['tools_seen'])} | {j['error']} |"
        for j in run["jobs"]
    ]
    lines += [
        "",
        "| role | requests | input tokens | output tokens |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {role} | {u['requests']} | {u['input_tokens']} | {u['output_tokens']} |"
        for role, u in run["usage"].items()
    ]
    lines += [
        "",
        "| provider process | peak MB | CPU s | alive 30 s after | survived app close |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| `{p['command']}` | {p['peak_mb']} | {p['cpu_s']} | {p['alive_after_work']} | {p['survived_app_close']} |"
        for p in run["providers"]
    ]
    app = stats.totals(run, "footprint")
    provider = stats.totals(run, "footprint", stats.pids_of(run, "provider"))
    lines += [
        "",
        f"App peak {max((v for _, v in app), default=0):.0f} MB, provider processes peak "
        f"{max((v for _, v in provider), default=0):.0f} MB (PSS + SwapPss, sampled).",
        f"Errors in the app log: {run['log_errors']}.",
        "Provider wait is each step's time minus the time the app's processes were computing "
        "(at most one core). Repainting while waiting counts as computing, so do not rely "
        "on this split under software rendering.",
        "",
    ]
    return "\n".join(lines)
