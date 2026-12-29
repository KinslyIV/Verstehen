"""Interleaved runs of two or more variants that resume where they stopped."""

import fcntl
import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from bench import environment
from bench.launcher import load_variant
from bench.run import Options, run_once, write_json

ATTEMPTS = 2
TURN_SECONDS = 2


@contextmanager
def machine_lock(path: Path | None) -> Iterator[None]:
    """Hold a shared lock file for one launch, then pause so a waiting process gets its turn."""
    if path is None:
        yield
        return
    with path.open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield
    time.sleep(TURN_SECONDS)


def usable(run: dict, allow_contended: bool) -> bool:
    return not run["failed"] and (allow_contended or not run["contention"]["contended"])


def order(count: int, number: int) -> list[int]:
    """Variant positions in launch order, rotated each round so drift favours none."""
    return [(number + position) % count for position in range(count)]


def run_directory(directory: Path, number: int, position: int, name: str) -> Path:
    return directory / f"round-{number}-{position}-{name}"


def complete_pairs(
    directory: Path, manifest: dict, other: int
) -> list[tuple[int, dict, dict]]:
    """(round, first variant's run, `other`'s run) for rounds where both exist and count."""
    pairs = []
    for number in range(manifest["pairs"]):
        paths = [
            run_directory(directory, number, i, manifest["variants"][i]) / "run.json"
            for i in (0, other)
        ]
        if not all(path.exists() for path in paths):
            continue
        a, b = (json.loads(path.read_text()) for path in paths)
        allowed = manifest["allow_contended"]
        if usable(a, allowed) and usable(b, allowed):
            pairs.append((number, a, b))
    return pairs


def finished(
    directory: Path,
    variant: str,
    options: Options,
    expected: dict[str, str],
    allow_contended: bool = False,
) -> bool:
    """A saved run counts when it is usable with the same variant, options and fingerprint."""
    path = directory / "run.json"
    if not path.exists():
        return False
    run = json.loads(path.read_text())
    if not usable(run, allow_contended):
        return False
    differs = [k for k, v in expected.items() if run["environment"].get(k) != v]
    if run["variant"] != variant:
        differs.append("variant")
    if run["options"] != asdict(options):
        differs.append("options")
    if differs:
        raise SystemExit(
            f"{path} was recorded with another {', '.join(differs)}; use a new directory."
        )
    return True


def display_of(run: dict) -> tuple[object, object]:
    """What only the running app knows: its scale and the display system it connected to."""
    environment = run["environment"]
    return environment.get("scale"), environment.get("window_system")


def require_same_display(
    run: dict, earlier: tuple[object, object], directory: Path
) -> None:
    """Keep a run from another screen out of the results, and stop before adding more."""
    if display_of(run) != earlier:
        run["failed"] = (
            f"scale or window system {display_of(run)} differs from {earlier}"
        )
        write_json(directory / "run.json", run)
        raise SystemExit(f"{directory}: {run['failed']}; use a new directory.")


def compare(
    names: list[str],
    pairs: int,
    options: Options,
    output: Path,
    allow_contended: bool = False,
    lock: Path | None = None,
) -> bool:
    """False when some run kept failing or contended; finished runs are never repeated."""
    output.mkdir(parents=True, exist_ok=True)
    expected = []
    for name in names:
        env = {**os.environ, **load_variant(name).env}
        expected.append(environment.fingerprint(name, env))
    pending = []
    displays: dict[int, tuple[object, object]] = {}
    for number in range(pairs):
        for side in order(len(names), number):
            directory = run_directory(output, number, side, names[side])
            if finished(
                directory, names[side], options, expected[side], allow_contended
            ):
                run = json.loads((directory / "run.json").read_text())
                displays[side] = display_of(run)
            else:
                pending.append((number, side, directory))
    manifest = {"variants": names, "pairs": pairs, "allow_contended": allow_contended}
    write_json(output / "compare.json", manifest)
    complete = True
    for number, side, directory in pending:
        for attempt in range(ATTEMPTS):
            label = f"round {number + 1}/{pairs}: {names[side]}"
            print(f"{label} (attempt {attempt + 1})", flush=True)
            with machine_lock(lock):
                run = run_once(names[side], options, directory)
            if usable(run, allow_contended):
                require_same_display(
                    run, displays.setdefault(side, display_of(run)), directory
                )
                break
            reason = run["failed"] or "; ".join(run["contention"]["reasons"])
            print(f"  not counted: {reason[:300]}", flush=True)
        else:
            complete = False
    return complete
