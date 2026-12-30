import os
import subprocess
from pathlib import Path

import pytest

from verstehen.desktop import renderer_allocator as allocator


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Linux machine with mimalloc installed and nothing chosen by hand."""
    path = tmp_path / "libmimalloc.so.3"
    path.write_text("")
    monkeypatch.setattr(allocator, "LIBRARIES", (path,))
    monkeypatch.setattr(allocator.sys, "platform", "linux")
    for name in (
        allocator.PATH_VARIABLE,
        allocator.PROGRAM_VARIABLE,
        allocator.PRELOAD_VARIABLE,
        "LD_PRELOAD",
    ):
        monkeypatch.delenv(name, raising=False)
    return path


def test_only_chromium_s_start_sees_the_launcher(library: Path):
    with allocator.mimalloc_in_renderer():
        assert os.environ[allocator.PATH_VARIABLE] == str(allocator.LAUNCHER)
        assert os.environ[allocator.PRELOAD_VARIABLE] == str(library)
        assert Path(os.environ[allocator.PROGRAM_VARIABLE]).is_file()
        assert "LD_PRELOAD" not in os.environ
    assert allocator.PATH_VARIABLE not in os.environ


@pytest.mark.parametrize("chosen", [allocator.PATH_VARIABLE, "LD_PRELOAD"])
def test_a_choice_made_by_hand_is_kept(
    library: Path, monkeypatch: pytest.MonkeyPatch, chosen: str
):
    monkeypatch.setenv(chosen, "/chosen")
    with allocator.mimalloc_in_renderer():
        assert os.environ[chosen] == "/chosen"
        assert allocator.PRELOAD_VARIABLE not in os.environ
    assert os.environ[chosen] == "/chosen"


def test_without_mimalloc_nothing_changes(library: Path):
    library.unlink()
    with allocator.mimalloc_in_renderer():
        assert allocator.PATH_VARIABLE not in os.environ


def test_the_launcher_preloads_the_library_into_the_program_alone(tmp_path: Path):
    program = tmp_path / "helper"
    program.write_text('#!/bin/sh\necho "$LD_PRELOAD $MIMALLOC_PURGE_DELAY $*"\n')
    program.chmod(0o700)
    environment = {
        allocator.PROGRAM_VARIABLE: str(program),
        allocator.PRELOAD_VARIABLE: "libm.so.6",
    }
    started = subprocess.run(
        [allocator.LAUNCHER, "--type=zygote"],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert started.stdout == "libm.so.6 0 --type=zygote\n"
