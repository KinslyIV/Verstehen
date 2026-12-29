"""Usage (under on.sh): smaps.py RAW_DIR. One `qt` run that also dumps the renderer's and main
process's full smaps at idle and after each close. Diagnostic: its timings are not to be used.
"""

import shutil
import sys
from pathlib import Path

from bench.launcher import become_subreaper
from bench.run import Options, run_once
from bench.scenarios import Scenarios


def main() -> int:
    raw = Path(sys.argv[1])
    raw.mkdir(parents=True, exist_ok=True)
    cycle, close_heavy = Scenarios.cycle, Scenarios.close_heavy

    def dump(script: Scenarios, label: str) -> None:
        for pid, kind in script.record.sampler.classes().items():
            if kind in ("main", "renderer") and Path(f"/proc/{pid}/smaps").exists():
                shutil.copyfile(f"/proc/{pid}/smaps", raw / f"{label}.{kind}.{pid}")

    def dumping_cycle(script: Scenarios, number: int) -> None:
        if number == 0:
            dump(script, "idle")
        cycle(script, number)

    def dumping_close(script: Scenarios, number: int, settle: list[float]) -> None:
        close_heavy(script, number, settle)
        dump(script, f"closed{number}")

    Scenarios.cycle, Scenarios.close_heavy = dumping_cycle, dumping_close
    become_subreaper()
    options = Options(idle=20, settle=[10])
    return 1 if run_once("qt", options, raw / "run")["failed"] else 0


sys.exit(main())
