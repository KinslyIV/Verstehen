#!/usr/bin/env python3
"""A scripted stand-in for `agy acp`: an ACP agent that calls the MCP server it was given over HTTP.
The newest prompt's lines are its script: SAY, THINK, SLEEP, CALL, PCALL (run together), FOREIGN, CRASH."""

import asyncio
import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

LEVELS = ("low", "medium", "high", "xhigh")
MODELS = [
    {"modelId": f"{base}-{level}", "name": f"{name} ({level.capitalize()})"}
    for base, name in (
        ("gemini-4-neon", "Gemini 4 Neon"),
        ("gemini-4-carbon", "Gemini 4 Carbon"),
    )
    for level in LEVELS
] + [{"modelId": "gemini-pro-orchestrator", "name": "Orchestrator"}]
NEW_MESSAGE = "The new message:\n\n"


class Options:
    def __init__(self, arguments: list[str]):
        self.log = None
        self.hook_fails = False
        self.ignore_cancel = False
        self.cancel_error = False
        self.late_announce = False
        self.sign_in_required = False
        self.login_file_required = False
        self.gemini_dir = Path()
        self.agent = "verstehen"
        self.stall = ""
        self.tool_timeout = 60.0
        self.no_usage = False
        self.initialize_error = False
        self.tool_result_only = False
        self.stop_reason = "end_turn"
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        index = 0
        while index < len(arguments):
            argument = arguments[index]
            if argument == "--hook-fails":
                self.hook_fails = True
            elif argument == "--ignore-cancel":
                self.ignore_cancel = True
            elif argument == "--cancel-error":
                self.cancel_error = True
            elif argument == "--late-announce":
                self.late_announce = True
            elif argument == "--log":
                self.log = Path(arguments[index + 1])
                index += 1
            elif argument == "--sign-in-required":
                self.sign_in_required = True
            elif argument == "--login-file-required":
                self.login_file_required = True
            elif argument == "--gemini-dir":
                self.gemini_dir = Path(arguments[index + 1])
                index += 1
            elif argument == "--no-usage":
                self.no_usage = True
            elif argument == "--initialize-error":
                self.initialize_error = True
            elif argument == "--tool-result-only":
                self.tool_result_only = True
            elif argument == "--stop-reason":
                self.stop_reason = arguments[index + 1]
                index += 1
            elif argument == "--cache-read-tokens":
                self.cache_read_tokens = int(arguments[index + 1])
                index += 1
            elif argument == "--cache-write-tokens":
                self.cache_write_tokens = int(arguments[index + 1])
                index += 1
            elif argument == "--stall":
                self.stall = arguments[index + 1]
                index += 1
            elif argument == "--tool-timeout":
                self.tool_timeout = float(arguments[index + 1])
                index += 1
            elif argument == "--agent":
                self.agent = arguments[index + 1]
                index += 1
            index += 1


options = Options(sys.argv[1:])


def record(event: str, **fields: object) -> None:
    if options.log is not None:
        with options.log.open("a") as stream:
            stream.write(
                json.dumps({"event": event, "pid": os.getpid(), **fields}) + "\n"
            )


def send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def mcp_request(
    url: str, token: str, method: str, params: dict, request_id: int
) -> dict:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    ).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(
            request, timeout=options.tool_timeout if method == "tools/call" else 60
        ) as response:
            raw = response.read().decode()
    except urllib.error.HTTPError as error:
        return {"error": {"code": error.code, "message": error.read().decode()}}
    data = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
    return json.loads(data[0] if data else raw)


class Run:
    def __init__(self, request_id: object, text: str):
        self.request_id = request_id
        self.text = text
        self.cancelled = False
        self.superseded = False
        self.replied = False
        self.task: asyncio.Task | None = None


class Agent:
    def __init__(self) -> None:
        self.session_id = str(uuid.uuid4())
        self.mcp: dict | None = None
        self.tools: set[str] = set()
        self.run: Run | None = None
        self.loop_lock = asyncio.Lock()
        self.answers: dict[str, asyncio.Future] = {}
        self.next_id = 100
        self.used = 0
        self.call_counter = 0
        self.workspace = Path.cwd()

    def update(self, **fields: object) -> None:
        send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {"sessionId": self.session_id, "update": fields},
            }
        )

    def say(self, kind: str, text: str) -> None:
        self.used += len(text) // 4 + 1
        self.update(sessionUpdate=kind, content={"type": "text", "text": text})
        self.update(sessionUpdate="usage_update", used=self.used, size=1048576)

    async def handle(self, message: dict) -> None:
        method = message.get("method")
        if method is None:
            future = self.answers.pop(str(message["id"]), None)
            if future is not None and not future.done():
                future.set_result(message.get("result"))
            return
        params = message.get("params") or {}
        request_id = message.get("id")
        if method == options.stall:
            await asyncio.Event().wait()
        if method == "initialize":
            if options.initialize_error:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32603, "message": "Initialization failed"},
                    }
                )
                return
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": 1,
                        "agentInfo": {"name": "Fake agy", "version": "0"},
                    },
                }
            )
        elif method == "session/new":
            await self.new_session(request_id, params)
        elif method == "session/set_model":
            record("set_model", model=params.get("modelId"))
            send({"jsonrpc": "2.0", "id": request_id, "result": {}})
        elif method == "session/prompt":
            await self.prompt(request_id, params)
        elif method == "session/cancel":
            record("cancel")
            if options.ignore_cancel:
                return
            if self.run is not None:
                self.run.cancelled = True
                if options.cancel_error:
                    self.run.replied = True
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": self.run.request_id,
                            "error": {"code": -32603, "message": "Cancel failed"},
                        }
                    )
                if self.run.task is not None:
                    self.run.task.cancel()
        elif request_id is not None:
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": "no"},
                }
            )

    async def new_session(self, request_id: object, params: dict) -> None:
        self.workspace = Path(params["cwd"])
        agent_file = Path(params["cwd"]) / ".agents" / "agents" / f"{options.agent}.md"
        record(
            "new_session",
            cwd=params["cwd"],
            mcp=params.get("mcpServers"),
            agent=agent_file.read_text() if agent_file.is_file() else None,
        )
        login = options.gemini_dir / "antigravity-cli/antigravity-oauth-token"
        if options.sign_in_required or (
            options.login_file_required and not login.is_file()
        ):
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": "Authentication required"},
                }
            )
            return
        servers = params.get("mcpServers") or []
        if servers:
            server = servers[0]
            token = next(
                h["value"].removeprefix("Bearer ")
                for h in server["headers"]
                if h["name"] == "Authorization"
            )
            self.mcp = {"url": server["url"], "token": token}
            discovery = await asyncio.to_thread(
                mcp_request, server["url"], token, "server/discover", {}, 0
            )
            initialized = await asyncio.to_thread(
                mcp_request,
                server["url"],
                token,
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "fake-agy", "version": "0"},
                },
                1,
            )
            listed = await asyncio.to_thread(
                mcp_request,
                server["url"],
                token,
                "tools/list",
                {},
                2,
            )
            self.tools = {
                tool["name"] for tool in listed.get("result", {}).get("tools", [])
            }
            record(
                "discovered",
                discovery=discovery,
                initialized=initialized,
                tools=sorted(self.tools),
                settings_schemas=[
                    tool["inputSchema"]
                    for tool in listed["result"]["tools"]
                    if tool["name"] == "propose_settings_change"
                ],
            )
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "sessionId": self.session_id,
                    "models": {
                        "availableModels": MODELS,
                        "currentModelId": MODELS[0]["modelId"],
                    },
                },
            }
        )

    async def prompt(self, request_id: object, params: dict) -> None:
        blocks = params["prompt"]
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        record(
            "prompt",
            text=text,
            images=sum(1 for b in blocks if b.get("type") == "image"),
        )
        if self.run is not None and not self.run.replied:
            self.run.superseded = True
            self.run.replied = True
            send(
                {
                    "jsonrpc": "2.0",
                    "id": self.run.request_id,
                    "result": {"stopReason": "end_turn"},
                }
            )
        run = Run(request_id, text.split(NEW_MESSAGE)[-1])
        self.run = run
        async with self.loop_lock:
            if not run.superseded and not run.cancelled:
                run.task = asyncio.create_task(self.script(run))
                try:
                    await run.task
                except asyncio.CancelledError:
                    pass
        if not run.replied:
            run.replied = True
            reason = "cancelled" if run.cancelled else options.stop_reason
            result: dict = {"stopReason": reason}
            if reason != "cancelled" and not options.no_usage:
                result["usage"] = {
                    "inputTokens": self.used,
                    "outputTokens": 7,
                    "cachedReadTokens": options.cache_read_tokens,
                    "cachedWriteTokens": options.cache_write_tokens,
                    "thoughtTokens": 3,
                    "totalTokens": self.used + 7,
                }
            send({"jsonrpc": "2.0", "id": request_id, "result": result})

    async def pre_invocation(self) -> bool:
        hooks_file = self.workspace / ".agents" / "hooks.json"
        if options.hook_fails or not hooks_file.is_file():
            return False
        try:
            hooks = json.loads(hooks_file.read_text())[options.agent]["PreInvocation"]
            for hook in hooks:
                process = await asyncio.create_subprocess_exec(
                    "sh",
                    "-c",
                    hook["command"],
                    cwd=hooks_file.parent,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                stdout, _ = await process.communicate(b'{"event":"PreInvocation"}')
                result = json.loads(stdout)
                record("hook", result=result)
                if (
                    process.returncode == 0
                    and result.get("terminationBehavior") == "terminate"
                ):
                    return True
        except ValueError, KeyError, OSError:
            pass
        return False

    async def script(self, run: Run) -> None:
        lines = [line for line in run.text.splitlines() if line.strip()]
        index = 0
        while index < len(lines) and not run.superseded:
            if await self.pre_invocation():
                return
            verb, _, rest = lines[index].partition(" ")
            index += 1
            replies = []
            if verb == "SAY":
                self.say("agent_message_chunk", rest + "\n")
            elif verb == "THINK":
                self.say("agent_thought_chunk", rest)
            elif verb == "SLEEP":
                await asyncio.sleep(float(rest))
            elif verb == "CRASH":
                os._exit(3)
            elif verb in ("CALL", "FOREIGN"):
                replies = [
                    await self.call(
                        run,
                        rest if verb == "CALL" else f"{rest} {{}}",
                        foreign=verb == "FOREIGN",
                    )
                ]
            elif verb in ("PCALL", "SCALL"):
                group = [rest]
                while index < len(lines) and lines[index].startswith(verb + " "):
                    group.append(lines[index].removeprefix(verb + " "))
                    index += 1
                prepared = [
                    None
                    if verb == "SCALL" and options.late_announce
                    else self.prepare_call(item)
                    for item in group
                ]
                if verb == "PCALL":
                    replies = await asyncio.gather(
                        *(
                            self.call(run, item, prepared=call)
                            for item, call in zip(group, prepared)
                        )
                    )
                else:
                    replies = [
                        await self.call(run, item, prepared=call)
                        for item, call in zip(group, prepared)
                    ]
            if replies and not run.superseded and not options.tool_result_only:
                if await self.pre_invocation():
                    return
                for reply in replies:
                    if reply:
                        self.say("agent_message_chunk", reply)
        if not lines:
            self.say("agent_message_chunk", "Fake agy: nothing to do.\n")
        elif not any(
            line.split(" ")[0] in ("SAY", "CALL", "PCALL", "SCALL", "FOREIGN", "THINK")
            for line in lines
        ):
            self.say(
                "agent_message_chunk", f"Fake agy heard: {run.text.strip()[:80]}\n"
            )

    async def ask_permission(self, call: dict) -> bool:
        self.next_id += 1
        request_id = str(self.next_id)
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self.answers[request_id] = future
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "session/request_permission",
                "params": {
                    "sessionId": self.session_id,
                    "toolCall": call,
                    "options": [
                        {"optionId": "allow", "name": "Allow", "kind": "allow_once"},
                        {"optionId": "deny", "name": "Deny", "kind": "reject_once"},
                    ],
                },
            }
        )
        result = await future
        return result["outcome"].get("optionId") == "allow"

    def prepare_call(self, rest: str, foreign: bool = False) -> dict:
        name, _, raw_args = rest.partition(" ")
        args = json.loads(raw_args or "{}")
        self.call_counter += 1
        call_id = f"call_{self.call_counter}"
        acp_name = name if foreign else f"mcp_verstehen_{name}"
        call = {
            "sessionUpdate": "tool_call",
            "toolCallId": call_id,
            "name": acp_name,
            "args": {**args, "toolSummary": f"Run {name}"},
            "status": "in_progress",
            "kind": "other",
            "title": f"Run {acp_name}",
        }
        self.update(**call)
        self.update(
            **{**call, "sessionUpdate": "tool_call_update", "status": "pending"}
        )
        return call

    async def call(
        self, run: Run, rest: str, foreign: bool = False, prepared: dict | None = None
    ) -> str | None:
        name, _, raw_args = rest.partition(" ")
        args = json.loads(raw_args or "{}")
        if not foreign and name not in self.tools:
            return f"Tool {name} was not listed.\n"
        call = prepared or self.prepare_call(rest, foreign)
        if not await self.ask_permission(call):
            self.update(
                **{**call, "sessionUpdate": "tool_call_update", "status": "failed"}
            )
            return f"Denied {name}.\n"
        self.update(
            **{**call, "sessionUpdate": "tool_call_update", "status": "in_progress"}
        )
        assert self.mcp is not None
        response: dict
        try:
            response = await asyncio.to_thread(
                mcp_request,
                self.mcp["url"],
                self.mcp["token"],
                "tools/call",
                {"name": name, "arguments": args},
                self.call_counter,
            )
        except TimeoutError:
            response = {"error": {"message": "MCP request timed out"}}
        record("tool_result", name=name, response=response)
        result = response.get("result") or {}
        failed = "error" in response or bool(result.get("isError"))
        text = " ".join(
            c.get("text", "")
            for c in result.get("content", [])
            if c.get("type") == "text"
        )
        if "error" in response:
            text = str(response["error"].get("message"))
        self.update(
            **{
                **call,
                "sessionUpdate": "tool_call_update",
                "status": "failed" if failed else "completed",
            }
        )
        return f"{name} {'failed' if failed else 'returned'}: {text[:200]}\n"


async def main() -> None:
    record("start", argv=sys.argv[1:])
    reader = asyncio.StreamReader(limit=2**24)
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
    )
    agent = Agent()
    tasks: set[asyncio.Task] = set()
    while line := await reader.readline():
        task = asyncio.create_task(agent.handle(json.loads(line)))
        tasks.add(task)
        task.add_done_callback(tasks.discard)


asyncio.run(main())
