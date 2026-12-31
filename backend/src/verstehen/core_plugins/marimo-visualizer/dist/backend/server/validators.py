"""Short-lived processes that run a submitted notebook once, with one kept warm."""

import asyncio
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, nullcontext
from pathlib import Path

RUNNER = Path(__file__).with_name("validator_runner.py")
SENSITIVE = re.compile(
    r"API_KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH|^AWS_|^OPENAI_|^ANTHROPIC_"
    r"|^GEMINI_|^GH_|^GITHUB_|^AZURE_",
    re.I,
)
READY = (b"READY\n", b"READY\r\n")
UNCERTAIN_CLEANUP = threading.Event()
# The plugin's ownership lock: validators hold it too, so an orphaned one keeps it taken.
_LOCK_FD = os.environ.pop("LH_MARIMO_LOCK_FD", "")
INHERITED_FDS = (int(_LOCK_FD),) if _LOCK_FD else ()


class LogTail:
    """A pipe for a child's output that keeps only the last 6000 bytes."""

    def __init__(self):
        r, w = os.pipe()
        self.writer = os.fdopen(w, "wb", buffering=0)
        self.tail = bytearray()
        self.done = threading.Event()

        def drain():
            try:
                with os.fdopen(r, "rb", buffering=0) as reader:
                    while chunk := reader.read(8192):
                        self.tail.extend(chunk)
                        if len(self.tail) > 6000:
                            del self.tail[:-6000]
            finally:
                self.done.set()

        threading.Thread(target=drain, daemon=True).start()

    def fileno(self):
        return self.writer.fileno()

    def finish(self):
        self.done.wait(0.15)
        return self.tail.decode("utf-8", "replace")


def launch_permission(project):
    """The offline guard is only imported, so only installed, for lessons."""
    if project is not None:
        return nullcontext()
    from .offline import allow_process

    return allow_process()


def spawn_validator(directory, log, args, standby, project=None):
    """A project's validator runs in the project folder, with no offline guard."""
    env = {k: v for k, v in os.environ.items() if not SENSITIVE.search(k)}
    if project is not None:
        env["LH_PROJECT_DIR"] = str(project)
    env.update(
        MPLBACKEND="Agg",
        PYTHONIOENCODING="utf-8",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        BLIS_NUM_THREADS="1",
    )
    with launch_permission(project):
        return subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(RUNNER), *args],
            cwd=directory if project is None else project,
            env=env,
            stdin=subprocess.PIPE if standby else subprocess.DEVNULL,
            bufsize=0,
            stdout=log,
            stderr=log,
            start_new_session=True,
            pass_fds=INHERITED_FDS,
        )


def kill_validator(proc):
    # A completed group leader can leave ordinary descendants holding resource
    # pipes. Clean up this owned process group on successful exit too.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError:
        # Killing just the leader is a last resort, NOT a confirmed tree cleanup.
        UNCERTAIN_CLEANUP.set()
        if proc.poll() is None:
            proc.kill()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        UNCERTAIN_CLEANUP.set()
        raise


def forget_group(proc, listing):
    """Unlist a validator group once its processes are gone."""
    if proc.poll() is not None:
        listing.unlink(missing_ok=True)


class Validators:
    """Owns every validator process and its temporary directory until it exits.
    With a `project`, notebooks run in that folder and no process is kept warm, and the group
    of each running validator is listed in `groups`, so its owner can end them if this server dies.
    """

    def __init__(self, project=None, groups=None):
        self.project = project
        self.groups = groups
        if groups is not None:
            groups.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.closed = False
        self.active = {}
        self.standby = None

    def _spawn(self, path=None, args=None):
        # Hold the registry lock through Popen: shutdown can never snapshot a
        # partially launched worker. Its stack owns the directory until exit.
        worker = ExitStack()
        self.active[worker] = None
        try:
            worker.log = LogTail()
            with worker.log.writer:
                if path is None:
                    directory = Path(
                        worker.enter_context(tempfile.TemporaryDirectory())
                    )
                    worker.deadline = time.monotonic() + 45
                    args = [str(worker.deadline)]
                else:
                    directory = path.parent
                proc = worker.enter_context(
                    spawn_validator(
                        directory, worker.log, args, path is None, self.project
                    )
                )
                if self.groups is not None:
                    listing = self.groups / str(proc.pid)
                    worker.callback(forget_group, proc, listing)
                worker.callback(kill_validator, proc)
                self.active[worker] = proc
                if self.groups is not None:
                    listing.touch()
                return worker
        except BaseException:
            self._close(worker)
            raise

    def _close(self, worker):
        if self.standby is worker:
            self.standby = None
        worker.close()
        del self.active[worker]

    def _prepare(self):
        with self.lock:
            if self.closed or self.standby or len(self.active) >= 2 or self.project:
                return
            worker = self.standby = self._spawn()
            proc = self.active[worker]
        proc.wait()
        with self.lock:
            if self.standby is worker:
                self._close(worker)

    def start(self, stack, path, notes, receipt, token):
        """Hand the job to the warm process if it is ready, else start a cold one."""
        with self.lock:
            if self.closed:
                raise RuntimeError("Validator is shutting down")
            worker = self.standby
            if worker:
                proc = self.active[worker]
                alive = proc.poll() is None and time.monotonic() < worker.deadline - 0.1
                if alive and worker.log.tail.endswith(READY):
                    self.standby = None
                    job = dict(
                        path=str(path),
                        notes=str(notes),
                        receipt=str(receipt),
                        token=token,
                        cwd=str(path.parent),
                    )
                    payload = json.dumps(job).encode() + b"\n"
                    # Unbuffered, single write. Only a broken pipe or a short
                    # write proves that the terminating newline was not sent.
                    try:
                        sent = proc.stdin.write(payload)
                    except BrokenPipeError:
                        sent = 0
                    except OSError:
                        self._close(worker)
                        raise
                    if sent != len(payload):
                        self._close(worker)
                        worker = None
                else:
                    if not alive or len(self.active) >= 2:
                        self._close(worker)
                    worker = None
            if worker is None:
                worker = self._spawn(path, [str(path), str(notes), str(receipt), token])
            stack.callback(self.release, worker)
            return self.active[worker], worker.log

    def release(self, worker):
        with self.lock:
            if worker in self.active:
                self._close(worker)
            if not self.closed and not self.standby and len(self.active) < 2:
                if self.project is None:
                    threading.Thread(target=self._prepare, daemon=True).start()

    def standby_pid(self):
        worker = self.standby
        proc = self.active.get(worker)
        return proc.pid if proc and worker.log.tail.endswith(READY) else None

    def shutdown(self):
        with self.lock:
            self.closed = True
            for worker in list(self.active):
                self._close(worker)
        if UNCERTAIN_CLEANUP.is_set():
            raise RuntimeError("Could not verify cleanup of managed validators")


class RunLease:
    """One validation run, so a disconnected request can kill its process."""

    def __init__(self, report):
        self.lock = threading.Lock()
        self.cancelled = False
        self.proc = None
        self.report = report

    def bind(self, proc):
        with self.lock:
            if self.cancelled:
                raise RuntimeError("Validation cancelled")
            self.proc = proc

    def cancel(self):
        with self.lock:
            self.cancelled = True
            if self.proc is not None:
                kill_validator(self.proc)


def dry_run(validators, code, timeout, lease, filename="visualizer.py"):
    """Run the notebook once. Returns the failure output, or None."""
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        path = Path(tmp) / filename
        path.write_bytes(code.encode("utf-8"))
        notes, receipt = (
            path.with_name("_lh_notes.json"),
            path.with_name("_lh_receipt"),
        )
        token = secrets.token_hex(24)
        proc, log = validators.start(stack, path, notes, receipt, token)
        lease.bind(proc)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            done = notes.exists() and receipt.exists()
            if not done or receipt.read_bytes() != token.encode():
                return f"Notebook validation timed out after {timeout:g} seconds"
            return None
        if not receipt.exists() or receipt.read_bytes() != token.encode():
            if proc.returncode:
                return log.finish() or f"Python exited {proc.returncode}"
            return "Notebook validation exited without a valid completion receipt"
        try:
            lease.report.update(json.loads(notes.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass


async def run_connected(
    validators, request, code, timeout, report, filename="visualizer.py"
):
    """`dry_run` on a thread, cancelled if the client goes away."""
    lease = RunLease(report)
    job = asyncio.create_task(
        asyncio.to_thread(dry_run, validators, code, timeout, lease, filename)
    )
    try:
        while not job.done():
            await asyncio.wait({job}, timeout=0.08)
            if not job.done() and await request.is_disconnected():
                await asyncio.to_thread(lease.cancel)
                break
        return await asyncio.shield(job)
    finally:
        if not job.done():
            await asyncio.to_thread(lease.cancel)
            await asyncio.shield(job)
