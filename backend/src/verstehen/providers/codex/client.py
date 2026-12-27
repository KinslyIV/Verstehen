import asyncio
import contextlib
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from verstehen.providers.codex.binary import (
    MIN_VERSION,
    inspect_binary,
    prepend_binary_folder,
)
from verstehen.providers.codex.catalog import (
    CATALOG_FILE,
    CodexCatalog,
    load_catalog,
    thread_config,
)
from verstehen.providers.codex.errors import CodexError, CodexStopped

START_SECONDS = 30.0
STOP_SECONDS = 3.0
LINE_LIMIT = 64 * 1024 * 1024
STABLE_SECONDS = 10.0
FREE_FAILURES = 2
LONGEST_PAUSE_SECONDS = 60.0
TOOL_CALL = "item/tool/call"
STOPPED_EVENT: dict[str, Any] = {"method": "verstehen/stopped", "params": {}}
DECLINED_REQUESTS: dict[str, dict[str, Any]] = {
    "item/commandExecution/requestApproval": {"decision": "decline"},
    "item/fileChange/requestApproval": {"decision": "decline"},
    "mcpServer/elicitation/request": {"action": "decline"},
    "execCommandApproval": {"decision": "denied"},
    "applyPatchApproval": {"decision": "denied"},
}
Message = dict[str, Any]
AccountListener = Callable[[str, dict[str, Any]], None]
logger = logging.getLogger(__name__)


def codex_environment(home: Path, command: Path | None = None) -> dict[str, str]:
    """Our private Codex home, without inherited settings that could pick another login."""
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("CODEX_", "OPENAI_"))
    }
    env = (
        prepend_binary_folder(command, inherited) if command is not None else inherited
    )
    return {**env, "CODEX_HOME": str(home)}


def tool_names(tools: list[dict[str, Any]]) -> frozenset[str]:
    return frozenset(tool["name"] for tool in tools)


class CodexThread:
    """One ephemeral Codex conversation and the events its process sends for it.
    Its owner reads `events` and must call `forget`, which lets a retired process end.
    """

    def __init__(self, process: CodexProcess, thread_id: str, tools: frozenset[str]):
        self.process = process
        self.id = thread_id
        self.tools = tools
        self.events: asyncio.Queue[Message] = asyncio.Queue()
        self.active_turn: str | None = None

    @property
    def alive(self) -> bool:
        return self.process.alive

    def receive(self, message: Message) -> None:
        if message["method"] == "turn/started":
            self.active_turn = message["params"]["turn"]["id"]
        elif message["method"] == "turn/completed":
            self.active_turn = None
        self.events.put_nowait(message)

    async def request(self, method: str, **params: Any) -> dict[str, Any]:
        return await self.process.request(method, threadId=self.id, **params)

    async def inject(self, items: list[dict[str, Any]]) -> None:
        await self.request("thread/inject_items", items=items)

    async def start_turn(
        self, items: list[dict[str, Any]], model: str, effort: str | None
    ) -> str:
        started = await self.request(
            "turn/start", input=items, model=model, effort=effort, summary="detailed"
        )
        return str(started["turn"]["id"])

    async def steer(self, turn_id: str, items: list[dict[str, Any]]) -> None:
        await self.request("turn/steer", expectedTurnId=turn_id, input=items)

    async def answer(self, request_id: object, result: dict[str, Any]) -> None:
        """Send the result of a tool call Codex is waiting on."""
        await self.process.send({"id": request_id, "result": result})

    async def interrupt(self, turn_id: str) -> None:
        await self.request("turn/interrupt", turnId=turn_id)

    async def unsubscribe(self) -> None:
        await self.request("thread/unsubscribe")

    def forget(self) -> None:
        self.process.threads.pop(self.id, None)
        self.process.stop_if_drained()


class CodexProcess:
    """One running `codex app-server`: matches replies to requests and events to threads.
    `CodexClient` starts and replaces it; a retired one ends with its last thread.
    """

    def __init__(
        self,
        generation: int,
        process: asyncio.subprocess.Process,
        on_stopped: Callable[[CodexProcess], None],
        on_closed: Callable[[CodexProcess], None],
        on_account_event: AccountListener,
    ):
        self.generation = generation
        self.process = process
        self.on_stopped = on_stopped
        self.on_closed = on_closed
        self.on_account_event = on_account_event
        self.started_at = time.monotonic()
        self.alive = True
        self.retired = False
        self.holds = 0
        self.threads: dict[str, CodexThread] = {}
        self.waiting: dict[int, asyncio.Future[Message]] = {}
        self.last_request = 0
        self.stopping: asyncio.Task[None] | None = None
        self.reader = asyncio.create_task(self.read())

    @property
    def in_use(self) -> bool:
        return bool(self.threads or self.holds or self.waiting)

    def hold(self) -> None:
        """Keep the process for work without a thread, such as a sign-in, until `release`."""
        self.holds += 1

    def release(self) -> None:
        self.holds -= 1
        self.stop_if_drained()

    async def send(self, message: Message) -> None:
        if not self.alive:
            raise CodexStopped
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        try:
            await self.process.stdin.drain()
        except ConnectionError as error:
            raise CodexStopped from error

    async def request(self, method: str, **params: Any) -> dict[str, Any]:
        self.last_request += 1
        request_id = self.last_request
        reply = asyncio.get_running_loop().create_future()
        self.waiting[request_id] = reply
        try:
            await self.send({"id": request_id, "method": method, "params": params})
            message = await reply
        finally:
            self.waiting.pop(request_id, None)
            if reply.done() and not reply.cancelled():
                reply.exception()
        if "error" in message:
            raise CodexError(
                f"Codex refused {method}: {message['error'].get('message')}"
            )
        return message.get("result") or {}

    async def start_device_login(self) -> dict[str, Any]:
        """Codex's `loginId`, `userCode`, and `verificationUrl`; an account event reports the outcome.
        The sign-in holds this process; the caller calls `release` once it ends.
        """
        self.hold()
        try:
            return await self.request("account/login/start", type="chatgptDeviceCode")
        except BaseException:
            self.release()
            raise

    async def cancel_login(self, login_id: str) -> None:
        await self.request("account/login/cancel", loginId=login_id)

    async def read(self) -> None:
        assert self.process.stdout is not None
        try:
            while line := await self.process.stdout.readline():
                await self.receive(json.loads(line))
        except ValueError, KeyError, TypeError, AttributeError, CodexStopped:
            logger.exception("Codex sent something Verstehen can't read")
        finally:
            self.stopped()
            try:
                async with asyncio.timeout(STOP_SECONDS):
                    await self.process.wait()
            except TimeoutError:
                logger.warning("Timed out waiting for the Codex server to exit")
            finally:
                self.on_closed(self)

    async def receive(self, message: Message) -> None:
        if "method" not in message:
            reply = self.waiting.get(message["id"])
            if reply is not None and not reply.done():
                reply.set_result(message)
            return
        method = message["method"]
        params = message["params"] = message.get("params") or {}
        thread = self.threads.get(params.get("threadId", ""))
        if "id" in message and (method != TOOL_CALL or thread is None):
            await self.decline(message)
        if thread is not None:
            thread.receive(message)
        elif method.startswith("account/"):
            self.on_account_event(method, params)

    async def decline(self, request: Message) -> None:
        """Refuse anything Codex asks for besides our own tools."""
        method = request["method"]
        if method in DECLINED_REQUESTS:
            await self.send({"id": request["id"], "result": DECLINED_REQUESTS[method]})
            return
        refusal = {"code": -32601, "message": "Verstehen does not support this."}
        await self.send({"id": request["id"], "error": refusal})

    def stopped(self) -> None:
        if not self.alive:
            return
        self.alive = False
        if self.process.stdin is not None:
            self.process.stdin.close()
        if self.process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()
        for reply in self.waiting.values():
            if not reply.done():
                reply.set_exception(CodexStopped())
        for thread in self.threads.values():
            thread.active_turn = None
            thread.events.put_nowait(STOPPED_EVENT)
        self.threads.clear()
        self.on_stopped(self)

    def stop_if_drained(self) -> None:
        if (
            self.retired
            and not self.threads
            and not self.holds
            and self.stopping is None
        ):
            self.stopping = asyncio.create_task(self.close())

    async def close(self) -> None:
        """End the process: by closing its input, then by force if it lingers."""
        if self.process.stdin is not None:
            self.process.stdin.close()
        try:
            async with asyncio.timeout(STOP_SECONDS):
                await self.process.wait()
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                self.process.kill()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(STOP_SECONDS):
                await asyncio.gather(self.reader, return_exceptions=True)


class CodexClient:
    """The shared `codex app-server` for one private Codex home, started on first use.
    A refreshed catalog or Codex update starts a new process; the old one finishes its threads.
    """

    def __init__(self, home: Path, find_command: Callable[[], Path | None]):
        self.home = home
        self.find_command = find_command
        self.on_account_event: AccountListener = lambda method, params: None
        self.on_retired: Callable[[], Awaitable[None]] | None = None
        self.lock = asyncio.Lock()
        self.current: CodexProcess | None = None
        self.processes: set[CodexProcess] = set()
        self.loaded_catalog: CodexCatalog | None = None
        self.generation = 0
        self.failures = 0
        self.resume_at = 0.0
        self.closing = False

    async def request(self, method: str, **params: Any) -> dict[str, Any]:
        return await (await self.connect()).request(method, **params)

    async def read_account(self) -> dict[str, Any]:
        return await self.request("account/read")

    async def logout(self) -> None:
        await self.request("account/logout")

    async def list_models(self) -> list[dict[str, Any]]:
        return (await self.request("model/list"))["data"]

    async def start_thread(
        self,
        model: str,
        instructions: str,
        tools: list[dict[str, Any]],
        *,
        native_web_search: bool = False,
    ) -> CodexThread:
        process = await self.connect()
        return await self.open_thread(
            process,
            tools,
            model=model,
            baseInstructions=instructions,
            config=thread_config(native_web_search),
        )

    async def open_thread(
        self, process: CodexProcess, tools: list[dict[str, Any]], **params: Any
    ) -> CodexThread:
        process.hold()
        try:
            started = await process.request(
                "thread/start",
                ephemeral=True,
                environments=[],
                sandbox="read-only",
                approvalPolicy="never",
                cwd=str(self.home / "empty-cwd"),
                dynamicTools=tools,
                experimentalRawEvents=True,
                **params,
            )
            thread = CodexThread(
                process, str(started["thread"]["id"]), tool_names(tools)
            )
            process.threads[thread.id] = thread
            return thread
        finally:
            process.release()

    async def catalog(self) -> CodexCatalog:
        """The models of the installed Codex, read once per version."""
        await self.connect()
        assert self.loaded_catalog is not None
        return self.loaded_catalog

    async def refresh_catalog(self) -> CodexCatalog:
        """Read the models again; new work uses a fresh process when they or Codex changed."""
        async with self.lock:
            previous = self.loaded_catalog
            command, version = await self.find_usable()
            changed = await self.load_catalog(command, version)
            if previous is not None and previous.version != version:
                changed = True
        if changed:
            await self.retire()
        assert self.loaded_catalog is not None
        return self.loaded_catalog

    async def connect(self) -> CodexProcess:
        async with self.lock:
            if self.closing:
                raise CodexError("Codex is shutting down.")
            if self.current is not None and self.current.alive:
                return self.current
            if (pause := self.resume_at - time.monotonic()) > 0:
                raise CodexError(
                    f"Codex keeps stopping. Try again in {round(pause) + 1} seconds."
                )
            command, version = await self.find_usable()
            try:
                self.current = await self.launch(command, version)
            except (CodexError, OSError, TimeoutError) as error:
                self.record_failure()
                if isinstance(error, CodexError):
                    raise
                raise CodexError("Codex did not start.") from error
            return self.current

    async def find_usable(self) -> tuple[Path, str]:
        status = await inspect_binary(self.find_command())
        if not status.usable or status.path is None or status.version is None:
            raise CodexError(status.reason or "Codex can't be used.", status.state)
        return status.path, status.version

    async def load_catalog(self, command: Path, version: str) -> bool:
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.loaded_catalog, changed = await load_catalog(
            command, self.home, codex_environment(self.home, command), version
        )
        return changed

    async def launch(self, command: Path, version: str) -> CodexProcess:
        if self.loaded_catalog is None or self.loaded_catalog.version != version:
            await self.load_catalog(command, version)
        cwd = self.home / "empty-cwd"
        cwd.mkdir(exist_ok=True)
        self.generation += 1
        process = CodexProcess(
            self.generation,
            await asyncio.create_subprocess_exec(
                str(command),
                "app-server",
                "-c",
                f"model_catalog_json={json.dumps(str(self.home / CATALOG_FILE))}",
                "-c",
                'cli_auth_credentials_store="file"',
                cwd=cwd,
                env=codex_environment(self.home, command),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=LINE_LIMIT,
            ),
            self.process_stopped,
            self.processes.discard,
            lambda method, params: self.on_account_event(method, params),
        )
        self.processes.add(process)
        try:
            async with asyncio.timeout(START_SECONDS):
                await self.check(process)
        except BaseException:
            await process.close()
            raise
        return process

    async def check(self, process: CodexProcess) -> None:
        """Refuse a server that isn't the supported version or lacks the features we rely on."""
        hello = await process.request(
            "initialize",
            clientInfo={"name": "verstehen", "title": "Verstehen", "version": "1"},
            capabilities={
                "experimentalApi": True,
                "optOutNotificationMethods": ["item/completed"],
            },
        )
        served = re.search(r"/(\d+)\.(\d+)\.(\d+)", str(hello.get("userAgent")))
        if served is None or tuple(map(int, served.groups())) < MIN_VERSION:
            raise CodexError("This Codex version is not supported.")
        await process.send({"method": "initialized"})
        probe = {
            "type": "function",
            "name": "self_check",
            "description": "",
            "inputSchema": {"type": "object", "properties": {}},
        }
        thread = await self.open_thread(process, [probe], config=thread_config(False))
        await thread.unsubscribe()
        thread.forget()

    def process_stopped(self, process: CodexProcess) -> None:
        if self.current is not process:
            return
        self.current = None
        if time.monotonic() - process.started_at < STABLE_SECONDS:
            self.record_failure()
        else:
            self.failures = 0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures > FREE_FAILURES:
            pause = min(2.0**self.failures, LONGEST_PAUSE_SECONDS)
            self.resume_at = time.monotonic() + pause

    async def retire(self) -> None:
        """Send new work to a fresh process while the current one finishes its threads."""
        process, self.current = self.current, None
        if process is None:
            return
        process.retired = True
        if self.on_retired is not None:
            await self.on_retired()
        process.stop_if_drained()

    async def stop_if_unused(self) -> None:
        """Stop Codex when nothing needs it; the next request starts it again."""
        if self.current is not None and not self.current.in_use:
            await self.retire()

    async def reset(self) -> None:
        """Stop every process and its threads; the next request starts Codex again."""
        await self.stop_processes()
        async with self.lock:
            await self.stop_processes()
            self.failures = 0
            self.resume_at = 0.0

    async def stop_processes(self) -> None:
        self.current = None
        await asyncio.gather(*(process.close() for process in list(self.processes)))

    async def close(self) -> None:
        self.closing = True
        await self.reset()
