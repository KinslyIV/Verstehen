"""A lesson turn and a side chat through the real Agent SDK against a scripted CLI."""

import json
import os
import subprocess
import sys
from pathlib import Path

# Uses one declared tool per lesson or Side Chat before returning text.
FAKE_CLI = """
import json, sys

if sys.argv[1:2] in (["--version"], ["-v"]):
    print("2.1.327 (Claude Code)")
    raise SystemExit

def send(**message):
    print(json.dumps(message), flush=True)

def event(**value):
    send(type="stream_event", uuid="u", session_id="s", event=value)

def result(turns):
    send(type="result", subtype="success", duration_ms=1, duration_api_ms=1,
         is_error=False, num_turns=turns, session_id="s",
         usage={"input_tokens": 11, "output_tokens": 7})

prompt = sys.argv[sys.argv.index("--system-prompt") + 1]
side_chat = "<lesson>" in prompt
use_tools = "--mcp-config" in sys.argv
for line in sys.stdin:
    message = json.loads(line)
    if message["type"] == "control_request":
        info = {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"},
                "models": [], "maxTokens": 200000}
        send(type="control_response", response={"subtype": "success",
             "request_id": message["request_id"], "response": info})
    elif message["type"] != "user":
        continue
    elif message.get("shouldQuery") is False:
        result(0)
    else:
        answered = "tool_result" in line
        send(type="system", subtype="init", apiKeySource="none",
             claude_code_version="2.1.327")
        event(type="message_start", message={"id": "msg", "type": "message",
              "role": "assistant", "model": "claude-haiku", "content": [],
              "usage": {"input_tokens": 1, "output_tokens": 0}})
        if use_tools and not answered:
            tool = "read_lesson" if side_chat else "send_to_user"
            arguments = {} if side_chat else {"message": "Ratios compare."}
            event(type="content_block_start", index=0, content_block={
                  "type": "tool_use", "id": "toolu_1", "input": {},
                  "name": "mcp__pydantic_ai__" + tool})
            event(type="content_block_delta", index=0, delta={
                  "type": "input_json_delta",
                  "partial_json": json.dumps(arguments)})
        else:
            event(type="content_block_start", index=0,
                  content_block={"type": "text", "text": "A side answer."})
        event(type="content_block_stop", index=0)
        event(type="message_delta", usage={"output_tokens": 1}, delta={
              "stop_reason": "tool_use" if use_tools and not answered else "end_turn"})
        event(type="message_stop")
        result(1)
"""

SESSION = """
import sys, time
from pathlib import Path
from fastapi.testclient import TestClient
from verstehen.app import create_app
from verstehen.config import Settings

pick = {"account": "claude_code", "model": "haiku", "thinking_level": "low"}
with TestClient(create_app(Settings(Path(sys.argv[1]))), base_url="http://localhost") as client:
    def post(path, body):
        response = client.post(path, json=body)
        assert response.status_code == 200, response.text
        return response

    post("/api/settings/default-model", pick)
    assert client.put("/api/settings/models/cheap", json=pick).status_code == 200
    session = post("/api/sessions", {"title": None, "model": pick}).json()["id"]
    post(f"/api/sessions/{session}/input", {"type": "text", "text": "Teach ratios."})
    deadline = time.monotonic() + 30
    while (detail := client.get(f"/api/sessions/{session}").json())["turn_in_flight"]:
        assert time.monotonic() < deadline, detail
        time.sleep(0.05)
    assert not detail["turn_error"], detail["turn_error"]
    assert "Ratios compare." in str(detail["entries"]), detail["entries"]

    while client.get(f"/api/sessions/{session}").json()["title"] != "A side answer.":
        assert time.monotonic() < deadline, "the title job did not run"
        time.sleep(0.05)

    ask = {"text": "Why?", "anchor": {"entry_id": detail["entries"][-1]["entry_id"]}}
    thread = post(f"/api/sessions/{session}/side-chats", ask).json()
    stream = client.get(f"/api/sessions/{session}/side-chats/{thread['id']}/stream")
    assert "A side answer." in stream.text, stream.text

assert "anthropic" not in sys.modules, "Claude Code lessons must not load the SDK"
"""


def test_a_lesson_turn_and_side_chat_run_without_the_anthropic_sdk(tmp_path: Path):
    cli = tmp_path / "bin/claude"
    cli.parent.mkdir()
    cli.write_text(f"#!{sys.executable}\n{FAKE_CLI}")
    cli.chmod(0o700)
    (tmp_path / "data").mkdir()
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "PATH": f"{cli.parent}{os.pathsep}{os.environ['PATH']}",
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
    }
    result = subprocess.run(
        [sys.executable, "-c", SESSION, str(tmp_path / "data")],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, json.dumps([result.stdout, result.stderr[-6000:]])
