"""Interleaved A/B runs that resume where they stopped."""

import json
from dataclasses import asdict
from pathlib import Path

from bench import environment
from bench.run import Options, run_once, write_json

ATTEMPTS = 2


def usable(run: dict, allow_contended: bool) -> bool:
    return not run["failed"] and (allow_contended or not run["contention"]["contended"])


def finished(
    directory: Path,
    variant: str,
    options: Options,
    revision: str,
    allow_contended: bool = False,
) -> bool:
    """A saved run counts when it is usable with the same variant, options and revision."""
    path = directory / "run.json"
    if not path.exists():
        return False
    run = json.loads(path.read_text())
    if not usable(run, allow_contended):
        return False
    saved = (run["variant"], run["options"], run["environment"]["revision"])
    if saved != (variant, asdict(options), revision):
        raise SystemExit(
            f"{path} was recorded with another variant, options or revision; use a new directory."
        )
    return True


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
    revision = environment.git("rev-parse", "HEAD")
    pending = []
    for pair in range(pairs):
        for side in order(pair):
            directory = output / f"pair-{pair}-{side}"
            if not finished(directory, names[side], options, revision, allow_contended):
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
                break
            reason = run["failed"] or "; ".join(run["contention"]["reasons"])
            print(f"  not counted: {reason[:300]}", flush=True)
        else:
            complete = False
    return complete
