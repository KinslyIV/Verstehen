"""`verstehen quit`, against a scripted backend's control socket."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from verstehen.cli import main
from verstehen.local.client import quit_backend
from verstehen.local.control import Control, Peer
from verstehen.local.endpoint import (
    Advertisement,
    advertise,
    build_id,
    claim,
    read_advertisement,
    socket_path,
)
from verstehen.local.messages import QuitRefused
from verstehen.local.window_link import Windows


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path))
    return tmp_path.resolve()


@pytest.fixture
def backend(data_dir: Path) -> Iterator[Control]:
    control = Control(socket_path(data_dir), Windows(), build_id())
    control.listen()
    lock = claim(data_dir)
    assert lock is not None
    advertise(lock, Advertisement(pid=os.getpid(), socket=str(control.path), port=1))
    control.ready(1)
    yield control
    control.stop_listening()
    os.close(lock)


def test_with_no_backend_there_is_nothing_to_do_and_none_is_started(data_dir: Path):
    assert quit_backend() is None
    assert read_advertisement(data_dir) is None


def test_a_refusal_is_printed_and_fails_the_command(
    backend: Control, capsys: pytest.CaptureFixture[str]
):
    asked: list[bool] = []

    def refuse(peer: Peer, force: bool) -> None:
        asked.append(force)
        peer.channel.send(QuitRefused(reason="Still working: a reply."))

    backend.on_quit_request = refuse
    from verstehen.arguments import parse_arguments

    for argv, force in ((["quit"], False), (["quit", "--force"], True)):
        with pytest.raises(SystemExit) as ended:
            main(parse_arguments(argv))
        assert ended.value.code == 1
        assert asked[-1] is force
    assert "Still working: a reply." in capsys.readouterr().err


def test_a_backend_that_quits_ends_the_command_quietly(backend: Control):
    def quit(peer: Peer, force: bool) -> None:
        backend.stop_listening()
        peer.channel.close()

    backend.on_quit_request = quit
    assert quit_backend() is None


def test_a_backend_too_old_to_understand_is_reported(backend: Control):
    # It hangs up on a message it does not know, and stays.
    backend.on_quit_request = lambda peer, force: peer.channel.close()
    assert quit_backend() == "This Verstehen is too old to be quit this way."
