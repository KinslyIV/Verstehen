"""Measure the Qt backend-PDF phase, render heartbeat, and worker startup."""

import argparse
import json
import random
import signal
import tempfile
import threading
import time
from pathlib import Path

from bench import run
from bench.launcher import become_subreaper
from bench.scenarios import Scenarios
from bench.seed import reader_script, write_pdf, write_scans


class PdfScenarios(Scenarios):
    def cycle(self, number: int) -> None:
        with self.record.phase("backend-pdf", number):
            self.backend_pdf(number)


def stop(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def pdf_script(cycles: int, scans: str, _demo_build: bool) -> list[dict]:
    return [reply for cycle in range(cycles) for reply in reader_script(cycle, scans)]


def qt(output: Path) -> dict:
    become_subreaper()
    signal.signal(signal.SIGTERM, stop)
    run.Scenarios = PdfScenarios
    run.model_script = pdf_script
    return run.run_once("qt", run.Options(cycles=1, idle=3, settle=[10]), output)


def heartbeat(path: Path, in_process: bool) -> dict:
    from verstehen.pdf import operations

    from verstehen.jobs.workers.pdf_ops import pdf_render, read_pdf

    done = threading.Event()
    ready = threading.Event()
    gaps = []

    def tick() -> None:
        previous = time.monotonic()
        ready.set()
        while True:
            stopping = done.wait(0.005)
            now = time.monotonic()
            gaps.append(now - previous)
            previous = now
            if stopping:
                return

    thread = threading.Thread(target=tick)
    thread.start()
    ready.wait()
    start = time.monotonic()
    try:
        if in_process:
            operations.pdf_render(read_pdf(path), "1-6", 200)
        else:
            pdf_render(path, "1-6", 200)
        duration = time.monotonic() - start
    finally:
        done.set()
        thread.join()
    return {
        "mode": "in-process" if in_process else "worker",
        "render_ms": round(duration * 1000, 2),
        "max_gap_ms": round(max(gaps) * 1000, 2),
        "max_delay_over_5ms_ms": round(max(0, max(gaps) - 0.005) * 1000, 2),
    }


def startup(path: Path) -> dict:
    from verstehen.pdf.client import PdfWorker

    data = path.read_bytes()
    cold, warm = [], []
    for _ in range(5):
        worker = PdfWorker()
        try:
            for timings in (cold, warm):
                start = time.monotonic()
                worker.call("probe", data)
                timings.append(round((time.monotonic() - start) * 1000, 2))
        finally:
            worker.close()
    return {"cold_probe_ms": cold, "warm_probe_ms": warm}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["qt", "in-process", "worker", "startup"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "qt":
        result = qt(args.output)
        if result["failed"]:
            print(result["failed"])
        return bool(result["failed"])
    with tempfile.TemporaryDirectory(prefix="verstehen-pdf-trial-") as directory:
        path = Path(directory) / "trial.pdf"
        if args.mode == "startup":
            write_pdf(path, random.Random(11))
            result = startup(path)
        else:
            write_scans(path, random.Random(11))
            result = heartbeat(path, in_process=args.mode == "in-process")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
