"""Interleaved A/B runs that resume where they stopped."""

import json
import os
from dataclasses import asdict
from pathlib import Path

from bench import environment
from bench.launcher import load_variant
from bench.run import Options, run_once, write_json

ATTEMPTS = 2


def usable(run: dict, allow_contended: bool) -> bool:
    return not run["failed"] and (allow_contended or not run["contention"]["contended"])


def complete_pairs(directory: Path, manifest: dict) -> list[tuple[int, dict, dict]]:
    """(pair number, A, B) for the manifest's pairs where both runs exist and count."""
    pairs = []
    for pair in range(manifest["pairs"]):
        paths = [directory / f"pair-{pair}-{side}" / "run.json" for side in ("a", "b")]
        if not all(path.exists() for path in paths):
            continue
        a, b = (json.loads(path.read_text()) for path in paths)
        allowed = manifest["allow_contended"]
        if usable(a, allowed) and usable(b, allowed):
            pairs.append((pair, a, b))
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


def order(pair: int) -> tuple[str, str]:
    """A B, then B A, and so on, so drift over time does not favour one side."""
    return ("a", "b") if pair % 2 == 0 else ("b", "a")


def compare(
    a: str,
    b: str,
    pairs: int,
    options: Options,
    output: Path,
    allow_contended: bool = False,
) -> bool:
    """False when some run kept failing or contended; finished runs are never repeated."""
    output.mkdir(parents=True, exist_ok=True)
    names = {"a": a, "b": b}
    expected = {}
    for side, name in names.items():
        env = {**os.environ, **load_variant(name).env}
        expected[side] = environment.fingerprint(name, env)
    pending = []
    displays: dict[str, tuple[object, object]] = {}
    for pair in range(pairs):
        for side in order(pair):
            directory = output / f"pair-{pair}-{side}"
            if finished(
                directory, names[side], options, expected[side], allow_contended
            ):
                run = json.loads((directory / "run.json").read_text())
                displays[side] = display_of(run)
            else:
                pending.append((pair, side, directory))
    manifest = {**names, "pairs": pairs, "allow_contended": allow_contended}
    write_json(output / "compare.json", manifest)
    complete = True
    for pair, side, directory in pending:
        for attempt in range(ATTEMPTS):
            label = f"pair {pair + 1}/{pairs}: {side.upper()} {names[side]}"
            print(f"{label} (attempt {attempt + 1})", flush=True)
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
