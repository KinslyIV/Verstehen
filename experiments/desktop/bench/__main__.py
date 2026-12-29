"""`python -m bench run|compare|ladder|report|selftest`; see bench/README.md."""

import argparse
import signal
import socket
import sys
import time
from pathlib import Path

from bench.compare import compare
from bench.ladder import ladder
from bench.launcher import REPOSITORY, become_subreaper
from bench.live import PDF, PROVIDERS, run_live
from bench.report import render_directory
from bench.run import Options, run_once
from bench.selftest import selftest

RESULTS = REPOSITORY / "experiments" / "desktop" / "results"


def run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cycles", type=int, default=Options.cycles)
    parser.add_argument("--idle", type=float, default=Options.idle)
    parser.add_argument("--settle", type=float, nargs="+", help="idle after closing")
    parser.add_argument(
        "--study", action="store_true", help="the study session instead of the phases"
    )
    parser.add_argument("--repeats", type=int, default=Options.repeats)
    parser.add_argument(
        "--quiet", type=float, default=Options.quiet, help="seconds of study after it"
    )
    parser.add_argument(
        "--long", action="store_true", help="also wait for the 300 s trim"
    )
    parser.add_argument(
        "--demo-build", action="store_true", help="also build a demo (not on CEF)"
    )


def parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="bench")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("run", help="one run of every scenario")
    one.add_argument("variant")
    run_options(one)
    one.add_argument("--heap-snapshots", action="store_true", help="diagnostic run")
    one.add_argument("--screenshots", action="store_true", help="diagnostic run")
    pair = commands.add_parser(
        "compare", help="interleaved runs against the first variant; rerun to resume"
    )
    pair.add_argument("variants", nargs="+", metavar="variant")
    pair.add_argument("--pairs", type=int, default=5, help="rounds of every variant")
    run_options(pair)
    pair.add_argument("--lock", type=Path, help="lock this file around each launch")
    pair.add_argument(
        "--allow-contended", action="store_true", help="count runs on a busy machine"
    )
    steps = commands.add_parser("ladder", help="memory attribution; rerun to resume")
    steps.add_argument("--runs", type=int, default=5)
    steps.add_argument("--settle", type=float, default=10)
    for command in (one, pair, steps):
        command.add_argument("--label", default=command.prog.split()[-1])
        command.add_argument("--machine", default=socket.gethostname())
        command.add_argument(
            "--output", type=Path, help="reuse to resume on a later day"
        )
    live = commands.add_parser(
        "live", help="a few real model turns, once; uses the provider's subscription"
    )
    live.add_argument("provider", choices=sorted(PROVIDERS))
    live.add_argument("variant", nargs="?", default="qt")
    live.add_argument("--output", type=Path)
    live.add_argument(
        "--pdf", type=Path, help="copied into the temporary session folder"
    )
    live.add_argument(
        "--keep",
        action="store_true",
        help="keep the scratch folder to explain failures",
    )
    commands.add_parser("report", help="render a result directory").add_argument(
        "directory", type=Path
    )
    check = commands.add_parser(
        "selftest", help="prove slow and leaky fixtures show up"
    )
    check.add_argument("variant")
    return parser.parse_args()


def stop(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def main() -> int:
    arguments = parse()
    if arguments.command == "report":
        print(render_directory(arguments.directory))
        return 0
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, stop)
    become_subreaper()
    if arguments.command == "selftest":
        return 0 if selftest(arguments.variant) else 1
    if arguments.command == "live":
        output = arguments.output or RESULTS / socket.gethostname() / (
            f"{time.strftime('%Y-%m-%d')}-live-{arguments.provider}"
        )
        result = run_live(
            arguments.provider,
            arguments.variant,
            output,
            arguments.pdf or PDF,
            keep=arguments.keep,
        )
        print((output / "report.md").read_text())
        return (
            0 if result["model"] and not any(s["error"] for s in result["steps"]) else 1
        )
    output = arguments.output or RESULTS / arguments.machine / (
        f"{time.strftime('%Y-%m-%d')}-{arguments.label}"
    )
    if arguments.command == "ladder":
        complete = ladder(arguments.runs, arguments.settle, output)
    else:
        options = Options(
            cycles=arguments.cycles,
            idle=arguments.idle,
            settle=arguments.settle or ([60] if arguments.study else Options().settle),
            study=arguments.study,
            repeats=arguments.repeats,
            quiet=arguments.quiet,
            long=arguments.long,
            demo_build=arguments.demo_build,
        )
        if arguments.command == "compare":
            if len(arguments.variants) < 2:
                raise SystemExit("compare needs two or more variants")
            complete = compare(
                arguments.variants,
                arguments.pairs,
                options,
                output,
                arguments.allow_contended,
                arguments.lock,
            )
        else:
            options.heap_snapshots = arguments.heap_snapshots
            options.screenshots = arguments.screenshots
            complete = not run_once(arguments.variant, options, output)["failed"]
    print(render_directory(output))
    print(f"results: {output}")
    return 0 if complete else 1


sys.exit(main())
