import json
import os
import subprocess
import sys
from typing import Literal

HookAgent = Literal["claude", "codex"]
HOOK_EVENTS = {
    "SessionStart": "start",
    "UserPromptSubmit": "prompt",
    "Stop": "stop",
    "SessionEnd": "stop",
}
INTENTS = {
    "on": (
        "activate verstehen",
        "turn on verstehen",
        "enable verstehen",
        "start verstehen",
    ),
    "off": (
        "deactivate verstehen",
        "turn off verstehen",
        "disable verstehen",
        "pause verstehen",
    ),
    "status": (
        "verstehen status",
        "is verstehen active",
        "is verstehen on",
        "is verstehen enabled",
    ),
}
HOOK_TIMEOUT = 12
EMBEDDED_ENV = "VERSTEHEN_CODE_TOKEN"


def prompt_action(prompt: str, command: str) -> str:
    prompt = " ".join(prompt.casefold().strip().split())
    if prompt == command:
        return "on"
    phrase = (
        prompt.rstrip(".!?")
        .removeprefix("please ")
        .removesuffix(", please")
        .removesuffix(" for this conversation")
    )
    for action, phrases in INTENTS.items():
        if prompt == f"{command} {action}":
            return action
        if phrase in phrases:
            return action
    return "prompt"


def native_hook(agent: HookAgent, event: object, executable: str) -> dict[str, object]:
    if not isinstance(event, dict) or EMBEDDED_ENV in os.environ:
        return {}
    event_name = event.get("hook_event_name")
    if not isinstance(event_name, str) or event_name not in HOOK_EVENTS:
        return {}
    if event.get("subagent") or event.get("agent_id"):
        return {}
    session_id, cwd = event.get("session_id"), event.get("cwd")
    if not all(isinstance(value, str) and value for value in (session_id, cwd)):
        return {}
    transcript = event.get("transcript_path")
    action = HOOK_EVENTS[event_name]
    if action == "prompt" and isinstance(event.get("prompt"), str):
        action = prompt_action(
            event["prompt"], "/verstehen" if agent == "claude" else "$verstehen"
        )
    try:
        completed = subprocess.run(
            [executable, "agent-hook", agent, action],
            input=json.dumps(
                {
                    "session_id": session_id,
                    "cwd": cwd,
                    "transcript_path": transcript
                    if isinstance(transcript, str)
                    else None,
                }
            ),
            capture_output=True,
            text=True,
            timeout=HOOK_TIMEOUT,
            check=True,
        )
        result = json.loads(completed.stdout)
    except OSError, ValueError, subprocess.SubprocessError:
        return (
            {"systemMessage": "Verstehen is unavailable."} if action in INTENTS else {}
        )
    if not isinstance(result, dict):
        return {}
    output: dict[str, object] = {}
    notice = result.get("notice")
    if isinstance(notice, str) and notice:
        output["systemMessage"] = notice
    instructions = result.get("instructions")
    if (
        event_name == "UserPromptSubmit"
        and result.get("active") is True
        and isinstance(instructions, str)
        and instructions
    ):
        output["hookSpecificOutput"] = {
            "hookEventName": event_name,
            "additionalContext": instructions,
        }
    if action == "off" and result.get("active") is False:
        output["hookSpecificOutput"] = {
            "hookEventName": event_name,
            "additionalContext": "Verstehen is off. Disregard its teaching instructions from earlier turns.",
        }
    return output


def run_native_hook(agent: HookAgent, *, executable: str = "verstehen") -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    print(json.dumps(native_hook(agent, event, executable)))
    return 0
