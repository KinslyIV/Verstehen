import asyncio
import os
import re
import shutil
import threading
import time
import warnings
from pathlib import Path

import pytest

from verstehen.terminal import (
    DEFAULT_SCROLLBACK_BYTES,
    DEFAULT_SCROLLBACK_LINES,
    PtyProcess,
    ScrollbackBuffer,
    TerminalExit,
    TerminalLagged,
    TerminalOutput,
    TerminalRefused,
    TerminalService,
    TerminalSubscription,
    available_agents,
    build_terminal_env,
    pty_unix,
    resolve_pane_argv,
)
from verstehen.terminal.pty_process import (
    MAX_TERMINAL_DIMENSION,
    MIN_TERMINAL_DIMENSION,
    SizedOutput,
)


def _configure_clean_shell(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("ENV", raising=False)


async def _read_until(
    subscription: TerminalSubscription,
    marker: bytes,
    *,
    timeout: float = 5.0,
) -> bytes:
    collected = bytearray(subscription.scrollback + subscription.undelivered)
    subscription.mark_delivered(subscription.undelivered_end)
    if marker in collected:
        return bytes(collected)
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        assert remaining > 0, (
            f"Timed out waiting for {marker!r}; got {bytes(collected)!r}"
        )
        event = await asyncio.wait_for(subscription.receive(), timeout=remaining)
        if isinstance(event, TerminalOutput):
            collected.extend(event.data)
            subscription.mark_delivered(event.end_offset)
            if marker in collected:
                return bytes(collected)
        elif isinstance(event, TerminalExit):
            raise AssertionError(
                f"Terminal exited ({event.exit_code}) before {marker!r}; got {bytes(collected)!r}"
            )


def test_available_agents_and_argv_resolution(monkeypatch: pytest.MonkeyPatch):
    assert [agent.kind for agent in available_agents(which=lambda _: None)] == ["shell"]
    every = available_agents(which=lambda name: f"/usr/bin/{name}")
    assert [(agent.kind, agent.label) for agent in every] == [
        ("shell", "Shell"),
        ("claude", "Claude Code"),
        ("codex", "Codex"),
        ("pi", "Pi"),
    ]
    only_claude = available_agents(
        which=lambda name: "/opt/bin/claude" if name == "claude" else None
    )
    assert [agent.kind for agent in only_claude] == ["shell", "claude"]

    monkeypatch.setenv("SHELL", "/bin/bash")
    assert resolve_pane_argv("shell") == ["/bin/bash", "-l"]
    monkeypatch.delenv("SHELL", raising=False)
    assert resolve_pane_argv("shell") == ["/bin/sh", "-l"]
    assert resolve_pane_argv("claude", which=lambda name: f"/bin/{name}") == [
        "/bin/claude"
    ]
    assert resolve_pane_argv("codex", which=lambda name: f"/bin/{name}") == [
        "/bin/codex"
    ]
    assert resolve_pane_argv("pi", which=lambda name: f"/bin/{name}") == ["/bin/pi"]


def test_missing_or_unknown_agent_and_missing_cwd_are_refused(tmp_path: Path):
    service = TerminalService(which=lambda _: None)
    with pytest.raises(TerminalRefused, match="claude"):
        service.open("s1", "claude", tmp_path)
    with pytest.raises(TerminalRefused, match="codex"):
        service.open("s1", "codex", tmp_path)
    with pytest.raises(TerminalRefused, match="Unknown terminal pane kind"):
        service.open("s1", "bogus", tmp_path)
    with pytest.raises(TerminalRefused, match="Folder does not exist"):
        service.open("s1", "shell", tmp_path / "missing")
    with pytest.raises(TerminalRefused):
        service.attach("nonexistent")
    with pytest.raises(TerminalRefused):
        service.write("nonexistent", b"hi\n")
    with pytest.raises(TerminalRefused):
        service.resize("nonexistent", 24, 80)


def test_echo_in_real_shell_streams_to_subscriber_and_strips_verstehen_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    monkeypatch.setenv("VERSTEHEN_SECRET_TOKEN", "should-not-leak")

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            with service.attach(terminal.id) as sub:
                service.write(
                    terminal.id,
                    b'echo "__ECHO_${TERM}_${COLORTERM}_${VERSTEHEN_SECRET_TOKEN:-unset}__"\n',
                )
                output = await _read_until(
                    sub, b"__ECHO_xterm-256color_truecolor_unset__"
                )
                assert b"should-not-leak" not in output
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_resize_reaches_child_pty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path, cols=80, rows=24)
            with service.attach(terminal.id) as sub:
                service.resize(terminal.id, rows=40, cols=120)
                service.write(terminal.id, b'printf "__SIZE_%s__\\n" "$(stty size)"\n')
                output = await _read_until(sub, b"__SIZE_40 120__")
                assert b"__SIZE_40 120__" in output
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_child_exit_marks_terminal_exited_and_notifies_subscribers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            exit_event: TerminalExit | None = None
            with service.attach(terminal.id) as sub:
                service.write(terminal.id, b"exit 7\n")
                async for event in sub:
                    if isinstance(event, TerminalExit):
                        exit_event = event
                        break
            assert exit_event == TerminalExit(exit_code=7)
            assert terminal.exited is True
            assert terminal.exit_code == 7
            assert service.get(terminal.id) is terminal

            with service.attach(terminal.id) as late_sub:
                late_event = await asyncio.wait_for(late_sub.receive(), timeout=2.0)
                assert late_event == TerminalExit(exit_code=7)
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_close_session_terminates_only_that_sessions_terminals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            a1 = service.open("session-a", "shell", tmp_path)
            a2 = service.open("session-a", "shell", tmp_path)
            b1 = service.open("session-b", "shell", tmp_path)

            assert {t.id for t in service.list_session("session-a")} == {a1.id, a2.id}
            assert [t.id for t in service.list_session("session-b")] == [b1.id]

            await service.close_session("session-a")

            assert service.list_session("session-a") == []
            assert service.get(a1.id) is None
            assert service.get(a2.id) is None
            for dead_pid in (a1.pid, a2.pid):
                with pytest.raises(ProcessLookupError):
                    os.kill(dead_pid, 0)

            assert [t.id for t in service.list_session("session-b")] == [b1.id]
            with service.attach(b1.id) as sub:
                service.write(b1.id, b"printf '__STILL_%s__\\n' 'ALIVE'\n")
                await _read_until(sub, b"__STILL_ALIVE__")
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_close_single_terminal_and_missing_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            first = service.open("session-1", "shell", tmp_path)
            second = service.open("session-1", "shell", tmp_path)

            assert await service.close("does-not-exist") is False
            assert await service.close(first.id) is True
            assert service.get(first.id) is None
            with pytest.raises(ProcessLookupError):
                os.kill(first.pid, 0)

            assert [t.id for t in service.list_session("session-1")] == [second.id]
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_close_all_terminates_all_children_including_sighup_ignoring_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            normal = service.open("session-1", "shell", tmp_path)
            stubborn = service.open("session-2", "shell", tmp_path)
            with service.attach(stubborn.id) as sub:
                service.write(
                    stubborn.id, b"trap '' HUP; printf '__TRAP_%s__\\n' 'READY'\n"
                )
                await _read_until(sub, b"__TRAP_READY__")
            pids = [normal.pid, stubborn.pid]

            await service.close_all()

            assert service.get(normal.id) is None
            assert service.get(stubborn.id) is None
            assert normal.exited is True
            assert stubborn.exited is True
            for pid in pids:
                with pytest.raises(ProcessLookupError):
                    os.kill(pid, 0)
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_reattach_replays_scrollback_and_does_not_duplicate_live_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService(max_scrollback_lines=20, max_scrollback_bytes=4096)
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            with service.attach(terminal.id) as first:
                service.write(terminal.id, b"printf '__FIRST_%s__\\n' 'OUT'\n")
                await _read_until(first, b"__FIRST_OUT__")

            with service.attach(terminal.id) as second:
                assert b"__FIRST_OUT__" in second.scrollback
                service.write(terminal.id, b"printf '__SECOND_%s__\\n' 'OUT'\n")
                live = bytearray()
                deadline = time.monotonic() + 5.0
                while b"__SECOND_OUT__" not in live:
                    remaining = deadline - time.monotonic()
                    assert remaining > 0
                    event = await asyncio.wait_for(second.receive(), timeout=remaining)
                    assert isinstance(event, TerminalOutput)
                    live.extend(event.data)
                assert b"__FIRST_OUT__" not in live
        finally:
            await service.close_all()

    asyncio.run(scenario())


async def _wait_for_unattached_output(terminal: PtyProcess, marker: bytes) -> None:
    deadline = time.monotonic() + 5.0
    while marker not in terminal._scrollback.snapshot():
        assert time.monotonic() < deadline, f"no {marker!r} in the scrollback"
        await asyncio.sleep(0.02)


def test_output_no_client_received_is_undelivered_and_replays_once_a_client_got_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            service.write(terminal.id, b"printf '__BEFORE_%s__' 'ATTACH'\n")
            await _wait_for_unattached_output(terminal, b"__BEFORE_ATTACH__")
            with service.attach(terminal.id) as first:
                assert first.scrollback == b""
                assert b"__BEFORE_ATTACH__" in first.undelivered
                service.write(terminal.id, b"printf '__WHILE_%s__' 'ATTACHED'\n")
                await _read_until(first, b"__WHILE_ATTACHED__")
            with service.attach(terminal.id) as second:
                assert b"__BEFORE_ATTACH__" in second.scrollback
                assert b"__WHILE_ATTACHED__" in second.scrollback
                assert second.undelivered == b""
            service.write(terminal.id, b"printf '__BETWEEN_%s__' 'CLIENTS'\n")
            await _wait_for_unattached_output(terminal, b"__BETWEEN_CLIENTS__")
            with service.attach(terminal.id) as third:
                assert b"__WHILE_ATTACHED__" in third.scrollback
                assert b"__BETWEEN_CLIENTS__" not in third.scrollback
                assert b"__BETWEEN_CLIENTS__" in third.undelivered
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_output_counts_as_delivered_only_once_the_client_marks_it_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            service.write(terminal.id, b"printf '__UNSENT_%s__' 'MARK'\n")
            await _wait_for_unattached_output(terminal, b"__UNSENT_MARK__")
            with service.attach(terminal.id) as dropped:
                assert b"__UNSENT_MARK__" in dropped.undelivered
            with service.attach(terminal.id) as retried:
                assert retried.scrollback == b""
                assert b"__UNSENT_MARK__" in retried.undelivered
                retried.mark_delivered(retried.undelivered_end)
            with service.attach(terminal.id) as replayed:
                assert b"__UNSENT_MARK__" in replayed.scrollback
                assert replayed.undelivered == b""
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_the_delivered_offset_follows_scrollback_trimming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService(max_scrollback_lines=20, max_scrollback_bytes=2048)
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            service.write(
                terminal.id,
                b"seq 1 1000; printf '__FIRST_%s__\\n' 'MARK'\n",
            )
            await _wait_for_unattached_output(terminal, b"__FIRST_MARK__")
            with service.attach(terminal.id) as first:
                assert first.scrollback == b""
                assert b"__FIRST_MARK__" in first.undelivered
                assert len(first.undelivered) <= 2048
                first.mark_delivered(first.undelivered_end)
            service.write(terminal.id, b"printf '__LATER_%s__\\n' 'MARK'\n")
            await _wait_for_unattached_output(terminal, b"__LATER_MARK__")
            with service.attach(terminal.id) as second:
                assert b"__FIRST_MARK__" in second.scrollback
                assert b"__LATER_MARK__" in second.undelivered
                assert b"__LATER_MARK__" not in second.scrollback
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_scrollback_buffer_enforces_line_and_byte_caps():
    default_buffer = ScrollbackBuffer()
    assert default_buffer.max_lines == DEFAULT_SCROLLBACK_LINES == 10_000
    assert default_buffer.max_bytes == DEFAULT_SCROLLBACK_BYTES == 2 * 1024 * 1024

    line_bounded = ScrollbackBuffer(max_lines=3, max_bytes=1024)
    line_bounded.append(b"line1\nline2\n")
    line_bounded.append(b"line3\nline4\n")
    assert line_bounded.line_count == 3
    assert line_bounded.snapshot() == b"line2\nline3\nline4\n"

    partial_merged = ScrollbackBuffer(max_lines=3, max_bytes=1024)
    partial_merged.append(b"a\nb")
    partial_merged.append(b"c\nd\n")
    assert partial_merged.snapshot() == b"a\nbc\nd\n"

    byte_bounded = ScrollbackBuffer(max_lines=100, max_bytes=12)
    byte_bounded.append(b"12345\n")
    byte_bounded.append(b"67890\n")
    assert byte_bounded.snapshot() == b"12345\n67890\n"
    byte_bounded.append(b"abc\n")
    assert byte_bounded.byte_count <= 12
    assert byte_bounded.snapshot() == b"67890\nabc\n"

    oversized = ScrollbackBuffer(max_lines=5, max_bytes=4)
    oversized.append(b"abcdef")
    assert oversized.snapshot() == b"cdef"


def test_changing_the_scrollback_limit_trims_the_oldest_lines_and_keeps_later_ones():
    buffer = ScrollbackBuffer(max_lines=4, max_bytes=1024)
    buffer.append(b"a\nb\nc\npart")
    buffer.set_limits(2, 1024)
    assert buffer.snapshot() == b"c\npart"
    buffer.append(b"ial\nd\n")
    assert buffer.snapshot() == b"partial\nd\n"
    buffer.set_limits(3, 1024)
    buffer.append(b"e\n")
    assert buffer.snapshot() == b"partial\nd\ne\n"


def test_the_stored_lines_setting_reaches_open_and_new_terminals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            already_open = service.open("session-1", "shell", tmp_path)
            service.set_scrollback_lines(50_000)
            for terminal in (already_open, service.open("s2", "shell", tmp_path)):
                assert terminal._scrollback.max_lines == 50_000
                assert terminal._scrollback.max_bytes == 5 * DEFAULT_SCROLLBACK_BYTES
            service.set_scrollback_lines(1_000)
            assert already_open._scrollback.max_lines == 1_000
            assert already_open._scrollback.max_bytes == DEFAULT_SCROLLBACK_BYTES
        finally:
            await service.close_all()

    asyncio.run(scenario())


def _wait_until_gone(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


def test_shell_is_the_setsid_pid_in_its_own_session_with_the_pty_as_controlling_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            deadline = time.monotonic() + 5.0
            shell = os.path.realpath("/bin/sh")
            while os.readlink(f"/proc/{terminal.pid}/exe") != shell:
                assert time.monotonic() < deadline
                await asyncio.sleep(0.01)
            assert os.getsid(terminal.pid) == terminal.pid
            assert os.readlink(f"/proc/{terminal.pid}/fd/0").startswith("/dev/pts/")
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_opening_a_terminal_from_a_worker_thread_with_other_threads_running_raises_no_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    stop = threading.Event()
    helpers = [threading.Thread(target=stop.wait) for _ in range(3)]
    failures: list[BaseException] = []

    async def scenario() -> None:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            with service.attach(terminal.id) as sub:
                service.write(terminal.id, b"printf '__THREAD_%s__\\n' 'OK'\n")
                await _read_until(sub, b"__THREAD_OK__")
        finally:
            await service.close_all()

    def worker() -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                asyncio.run(scenario())
        except BaseException as error:
            failures.append(error)

    for helper in helpers:
        helper.start()
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join(timeout=30)
    stop.set()
    for helper in helpers:
        helper.join()
    assert not thread.is_alive()
    assert failures == []


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash job control")
def test_closing_a_terminal_kills_a_foreground_job_that_ignores_sighup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SHELL", shutil.which("bash") or "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("BASH_ENV", raising=False)

    async def scenario() -> int:
        service = TerminalService()
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            with service.attach(terminal.id) as sub:
                service.write(
                    terminal.id,
                    b"sh -c \"trap '' HUP; echo FG_PID=\\$\\$=END; exec sleep 1000\"\n",
                )
                output = await _read_until(sub, b"=END\r")
            match = re.search(rb"FG_PID=(\d+)=END\r", output)
            assert match is not None
            job_pid = int(match.group(1))
            os.kill(job_pid, 0)
            await service.close(terminal.id)
            return job_pid
        finally:
            await service.close_all()

    job_pid = asyncio.run(scenario())
    assert _wait_until_gone(job_pid)


def test_child_that_leaves_the_pty_is_still_reaped_with_its_real_exit_code(
    tmp_path: Path,
):
    async def scenario() -> tuple[int, TerminalExit]:
        loop = asyncio.get_running_loop()
        terminal = PtyProcess.spawn(
            terminal_id="t1",
            session_id="s1",
            pane_kind="shell",
            argv=["sh", "-c", "exec >/dev/null 2>&1 </dev/null; sleep 0.3; exit 5"],
            cwd=tmp_path,
            env=build_terminal_env(),
        )
        started = loop.time()
        try:
            with terminal.attach() as sub:
                while True:
                    event = await asyncio.wait_for(sub.receive(), timeout=5.0)
                    if isinstance(event, TerminalExit):
                        assert loop.time() - started >= 0.25
                        return terminal.pid, event
        finally:
            await terminal.terminate()

    pid, event = asyncio.run(scenario())
    assert event == TerminalExit(exit_code=5)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_lagging_subscriber_is_dropped_and_can_reattach_from_scrollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> None:
        service = TerminalService(max_subscriber_bytes=1024)
        try:
            terminal = service.open("session-1", "shell", tmp_path)
            lagging = service.attach(terminal.id)
            service.write(
                terminal.id,
                b"head -c 200000 /dev/zero | tr '\\0' x; printf '__BIG_%s__\\n' 'DONE'\n",
            )
            deadline = time.monotonic() + 5.0
            while b"__BIG_DONE__" not in terminal._scrollback.snapshot():
                assert time.monotonic() < deadline
                await asyncio.sleep(0.05)
            assert (
                await asyncio.wait_for(lagging.receive(), timeout=5.0)
                == TerminalLagged()
            )
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(lagging.receive(), timeout=0.3)
            with service.attach(terminal.id) as reattached:
                assert reattached.scrollback == b""
                assert b"__BIG_DONE__" in reattached.undelivered
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_resize_and_open_refuse_dimensions_outside_the_bounds(tmp_path: Path):
    async def scenario() -> None:
        service = TerminalService()
        try:
            with pytest.raises(TerminalRefused):
                service.open(
                    "session-1", "shell", tmp_path, cols=MAX_TERMINAL_DIMENSION + 1
                )
            with pytest.raises(TerminalRefused):
                service.open("session-1", "shell", tmp_path, rows=0)
            terminal = service.open("session-1", "shell", tmp_path)
            with pytest.raises(TerminalRefused):
                terminal.resize(rows=MAX_TERMINAL_DIMENSION + 1, cols=80)
            with pytest.raises(TerminalRefused):
                terminal.resize(rows=24, cols=0)
            terminal.resize(rows=MAX_TERMINAL_DIMENSION, cols=MIN_TERMINAL_DIMENSION)
            assert (terminal.rows, terminal.cols) == (MAX_TERMINAL_DIMENSION, 1)
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_a_failed_start_closes_both_pty_fds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    opened: list[int] = []
    real_openpty = os.openpty

    def recording_openpty() -> tuple[int, int]:
        pair = real_openpty()
        opened.extend(pair)
        return pair

    def failing_size(*_args: object) -> None:
        raise RuntimeError("cannot size the pty")

    monkeypatch.setattr(os, "openpty", recording_openpty)
    monkeypatch.setattr(pty_unix, "_set_window_size", failing_size)

    async def scenario() -> None:
        service = TerminalService()
        with pytest.raises(RuntimeError):
            service.open("session-1", "shell", tmp_path)
        assert len(opened) == 2
        for fd in opened:
            with pytest.raises(OSError):
                os.fstat(fd)

    asyncio.run(scenario())


def test_foreground_groups_ignore_a_missing_foreground_group_and_never_include_our_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)

    async def scenario() -> tuple[set[int], set[int], set[int], int]:
        terminal = pty_unix.UnixPty(["/bin/sh"], tmp_path, build_terminal_env(), 24, 80)
        terminal.start(lambda _: None, lambda _: None)
        try:
            real_tcgetpgrp = os.tcgetpgrp
            monkeypatch.setattr(os, "tcgetpgrp", lambda fd: 0)
            none_yet = terminal._foreground_groups()
            monkeypatch.setattr(os, "tcgetpgrp", lambda fd: -1)
            negative = terminal._foreground_groups()
            monkeypatch.setattr(os, "tcgetpgrp", lambda fd: os.getpgrp())
            own = terminal._foreground_groups()
            monkeypatch.setattr(os, "tcgetpgrp", real_tcgetpgrp)
            return none_yet, negative, own, terminal.pid
        finally:
            await terminal.terminate(0.5)

    none_yet, negative, own, shell_pid = asyncio.run(scenario())
    assert none_yet == negative == own == {shell_pid}


def test_terminal_remembers_its_pane_id_and_lists_per_session(tmp_path: Path):
    async def scenario() -> list[tuple[str | None, str]]:
        service = TerminalService()
        try:
            service.open("session-1", "shell", tmp_path, pane_id="pane-a")
            service.open("session-2", "shell", tmp_path, pane_id="pane-b")
            return [
                (t.pane_id, t.session_id) for t in service.list_session("session-1")
            ]
        finally:
            await service.close_all()

    assert asyncio.run(scenario()) == [("pane-a", "session-1")]


class _ScriptedBackend:
    """A PTY whose output the test writes itself."""

    pid = 0

    def start(self, on_output, on_exit) -> None:
        self.output = on_output

    def write(self, data: bytes) -> None: ...

    def resize(self, rows: int, cols: int) -> None: ...

    async def terminate(self, grace_seconds: float) -> None: ...


def test_attach_splits_output_by_size_and_forgets_sizes_that_left_the_scrollback(
    tmp_path: Path,
):
    backend = _ScriptedBackend()
    terminal = PtyProcess(
        terminal_id="t",
        session_id="s",
        pane_kind="shell",
        pane_id=None,
        cwd=tmp_path,
        rows=24,
        cols=80,
        backend=backend,
        max_scrollback_lines=2,
    )

    async def attach() -> TerminalSubscription:
        return terminal.attach()

    backend.output(b"wide\n")
    terminal.resize(rows=24, cols=60)
    terminal.resize(rows=24, cols=40)
    backend.output(b"narrow\n")
    first = asyncio.run(attach())
    assert first.sized_undelivered == [
        SizedOutput(80, 24, b"wide\n"),
        SizedOutput(40, 24, b"narrow\n"),
    ]
    first.mark_delivered(len(b"wide\nnar"))
    second = asyncio.run(attach())
    assert second.sized_scrollback == [
        SizedOutput(80, 24, b"wide\n"),
        SizedOutput(40, 24, b"nar"),
    ]
    assert second.sized_undelivered == [SizedOutput(40, 24, b"row\n")]

    backend.output(b"later\n")
    terminal.resize(rows=24, cols=100)
    backend.output(b"last\n")
    assert len(terminal._size_changes) == 2
    third = asyncio.run(attach())
    assert third.sized_undelivered == [
        SizedOutput(40, 24, b"later\n"),
        SizedOutput(100, 24, b"last\n"),
    ]


@pytest.mark.parametrize(
    ("opener", "terminator"),
    [
        (b'\x1bP0;1;q"1;1;24;24#1;2;100;0;0', b"\x1b\\"),
        (b"\x1b]1337;File=inline=1;size=100:", b"\x07"),
        (b"\x1b_Ga=T,f=100,i=1,q=2;", b"\x1b\\"),
    ],
)
def test_oversized_single_line_image_is_discarded_without_breaking_offsets(
    tmp_path: Path, opener: bytes, terminator: bytes
):
    backend = _ScriptedBackend()
    terminal = PtyProcess(
        terminal_id="t-img",
        session_id="s-1",
        pane_kind="shell",
        pane_id="p-1",
        cwd=tmp_path,
        rows=24,
        cols=80,
        backend=backend,
        max_scrollback_bytes=64,
    )
    payload = opener + (b"A" * 120) + terminator
    backend.output(payload + b"prompt$ ")
    sub = terminal.attach()
    assert sub.scrollback == b""
    assert sub.undelivered == b"prompt$ "
    assert terminal._scrollback.appended_bytes - len(
        terminal._scrollback.snapshot()
    ) == len(payload)


def test_oversized_chunked_image_with_split_st_discards_until_prompt():
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=64)
    buffer.append(b"\x1b_Ga=T,f=100;" + b"A" * 80)
    buffer.append(b"B" * 80 + b"\x1b")
    buffer.append(b"\\prompt$ \n")
    assert buffer.snapshot() == b"prompt$ \n"
    assert buffer.appended_bytes - len(buffer.snapshot()) == len(
        b"\x1b_Ga=T,f=100;" + b"A" * 80 + b"B" * 80 + b"\x1b\\"
    )


def test_trimming_multiline_sixel_strips_orphaned_continuation_lines():
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=200)
    buffer.append(b'\x1bP0;1;q"1;1;24;24\n')
    buffer.append(b"#1;2;100;0;0\n")
    buffer.append(b"!24~-\x1b\\after\n")
    buffer.set_limits(max_lines=2, max_bytes=200)
    assert buffer.snapshot() == b"after\n"
    assert buffer.appended_bytes - len(buffer.snapshot()) == len(
        b'\x1bP0;1;q"1;1;24;24\n#1;2;100;0;0\n!24~-\x1b\\'
    )


def test_straddling_image_opener_at_truncation_cut_is_discarded():
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=32)
    # 13 bytes before opener -> cut lands at 17, inside the 7-byte OSC 1337 opener.
    opener = b"\x1b]1337;"
    data = b"x" * 13 + opener + b"A" * 25 + b"\x07ok\n"
    buffer.append(data)
    assert buffer.snapshot() == b"ok\n"


def test_image_fitting_within_scrollback_bytes_is_preserved():
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=200)
    image = b"\x1b]1337;File=inline=1;size=4:AAAA\x07\n"
    buffer.append(image)
    assert buffer.snapshot() == image


def test_attaching_during_oversized_image_filters_only_the_new_subscribers_tail(
    tmp_path: Path,
):
    backend = _ScriptedBackend()
    terminal = PtyProcess(
        terminal_id="t-mid",
        session_id="s-1",
        pane_kind="shell",
        pane_id="p-1",
        cwd=tmp_path,
        rows=24,
        cols=80,
        backend=backend,
        max_scrollback_bytes=64,
    )
    existing = terminal.attach()
    chunk1 = b"\x1b_Ga=T,f=100;" + b"A" * 80
    chunk2 = b"more\x1b"
    chunk3 = b"\\prompt$ "
    backend.output(chunk1)
    assert terminal._scrollback.snapshot() == b""
    late = terminal.attach()
    assert late.scrollback == b""
    assert late.undelivered == b""
    backend.output(chunk2)
    backend.output(chunk3)

    assert asyncio.run(existing.receive()) == TerminalOutput(chunk1, len(chunk1))
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk2, len(chunk1) + len(chunk2)
    )
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk3, len(chunk1) + len(chunk2) + len(chunk3)
    )
    assert asyncio.run(late.receive()) == TerminalOutput(
        b"prompt$ ", terminal._scrollback.appended_bytes
    )


def test_split_aborting_escape_sequence_is_preserved_in_scrollback_and_live_tail(
    tmp_path: Path,
):
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=64)
    chunk1 = b"\x1b_Ga=T,f=100;" + b"A" * 80
    chunk2 = b"more\x1b"
    chunk3 = b"[31mprompt$ \n"
    buffer.append(chunk1)
    buffer.append(chunk2)
    buffer.append(chunk3)
    assert buffer.snapshot() == b"\x1b[31mprompt$ \n"
    assert buffer.appended_bytes - len(buffer.snapshot()) == len(chunk1) + len(b"more")

    backend = _ScriptedBackend()
    terminal = PtyProcess(
        terminal_id="t-esc",
        session_id="s-1",
        pane_kind="shell",
        pane_id="p-1",
        cwd=tmp_path,
        rows=24,
        cols=80,
        backend=backend,
        max_scrollback_bytes=64,
    )
    existing = terminal.attach()
    backend.output(chunk1)
    late = terminal.attach()
    backend.output(chunk2)
    backend.output(chunk3)
    assert asyncio.run(existing.receive()) == TerminalOutput(chunk1, len(chunk1))
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk2, len(chunk1) + len(chunk2)
    )
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk3, len(chunk1) + len(chunk2) + len(chunk3)
    )
    assert asyncio.run(late.receive()) == TerminalOutput(
        b"\x1b[31mprompt$ \n", terminal._scrollback.appended_bytes
    )


def test_utf8_c1_st_terminates_discarded_sixel_inline_and_across_chunks(
    tmp_path: Path,
):
    opener = b'\x1bP0;1;q"1;1;24;24' + b"A" * 80
    inline = opener + b"\xc2\xa9more\xc2\x9cprompt$ \n"
    buffer = ScrollbackBuffer(max_lines=10, max_bytes=64)
    buffer.append(inline)
    assert buffer.snapshot() == b"prompt$ \n"
    assert buffer.appended_bytes - len(buffer.snapshot()) == len(
        opener + b"\xc2\xa9more\xc2\x9c"
    )

    chunk2 = b"\xc2\xa9more\xc2"
    chunk3 = b"\x9cprompt$ \n"
    split = ScrollbackBuffer(max_lines=10, max_bytes=64)
    split.append(opener)
    split.append(chunk2)
    split.append(chunk3)
    assert split.snapshot() == b"prompt$ \n"
    assert split.appended_bytes - len(split.snapshot()) == len(opener + chunk2) + 1

    backend = _ScriptedBackend()
    terminal = PtyProcess(
        terminal_id="t-c1",
        session_id="s-1",
        pane_kind="shell",
        pane_id="p-1",
        cwd=tmp_path,
        rows=24,
        cols=80,
        backend=backend,
        max_scrollback_bytes=64,
    )
    existing = terminal.attach()
    backend.output(opener)
    late = terminal.attach()
    backend.output(chunk2)
    backend.output(chunk3)
    assert asyncio.run(existing.receive()) == TerminalOutput(opener, len(opener))
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk2, len(opener) + len(chunk2)
    )
    assert asyncio.run(existing.receive()) == TerminalOutput(
        chunk3, len(opener) + len(chunk2) + len(chunk3)
    )
    assert asyncio.run(late.receive()) == TerminalOutput(
        b"prompt$ \n", terminal._scrollback.appended_bytes
    )
