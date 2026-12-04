import argparse
import json
import re
import socket
import subprocess
from collections import Counter
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread


class FixtureServer(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response({"/missing": 404, "/broken": 500}.get(self.path, 200))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


class UnixConnection(HTTPConnection):
    def __init__(self, path: Path) -> None:
        super().__init__("localhost", timeout=40)
        self.path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


def draft_html(fixture: dict, origin: str) -> str:
    padding = fixture.get("padding", 0)
    html = fixture["html"] + (f"<!--{'x' * padding}-->" if padding else "")
    return html.replace("{server}", origin)


def check_socket(path: Path, fixture: dict, origin: str) -> dict:
    connection = UnixConnection(path)
    try:
        connection.request(
            "POST",
            "/demo",
            json.dumps(
                {"html": draft_html(fixture, origin), "probe": fixture["probe"]}
            ),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {body.decode()}")
    finally:
        connection.close()
    result = json.loads(body)
    console = result.pop("console_errors")
    failed = result.pop("failed_requests")
    return {
        **result,
        "page_errors": sorted(result["page_errors"]),
        "failed_request_urls": sorted(failed),
        "console_errors": sorted(
            item for item in console if not item.startswith("HTTP ")
        ),
        "http_error_statuses": sorted(
            item[5:8] for item in console if item.startswith("HTTP ")
        ),
    }


def expected(fixture: dict, origin: str) -> dict:
    report = json.loads(json.dumps(fixture["expect"]).replace("{server}", origin))
    messages = report.pop("console_errors")
    statuses = [
        match[1]
        for message in messages
        if (match := re.search(r"server responded with a status of (\d+)", message))
    ]
    return {
        **report,
        "page_errors": sorted(report["page_errors"]),
        "failed_request_urls": sorted(report["failed_request_urls"]),
        "console_errors": sorted(
            message
            for message in messages
            if not message.startswith(
                ("Failed to load resource:", "Not allowed to load local resource:")
            )
        ),
        "http_error_statuses": sorted(statuses),
    }


def observed(events: list[dict]) -> dict:
    def values(kind: str) -> list[str]:
        return [event["text"] for event in events if event["kind"] == kind]

    # The same failed load can be reported by the guard, resource, and DOM hooks.
    page_failures = Counter(values("resource-error") + values("request-error"))
    failed = (
        Counter(values("blocked")) | Counter(values("network-failed")) | page_failures
    )
    probes = values("probe")
    return {
        "console_errors": sorted(values("console")),
        "page_errors": sorted(
            values("page-error") + values("probe-error") + values("timeout")
        ),
        "failed_request_urls": sorted(failed.elements()),
        "http_error_statuses": sorted(
            text.split(maxsplit=1)[0] for text in values("http-error")
        ),
        "probe_result": json.loads(probes[-1]) if probes else None,
        "probed": bool(probes),
    }


def run(executable: Path, fixture: dict, origin: str, file: Path) -> list[dict]:
    file.write_text(draft_html(fixture, origin), encoding="utf-8")
    command = [str(executable), str(file)]
    if fixture["probe"] is not None:
        command.append(fixture["probe"])
    result = subprocess.run(
        command, capture_output=True, text=True, timeout=40, check=False
    )
    if result.returncode:
        raise RuntimeError(
            f"Probe exited with {result.returncode}\n{result.stdout}{result.stderr}"
        )
    return [json.loads(line) for line in result.stdout.splitlines()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument(
        "--socket", action="store_true", help="Send fixtures to a running Wails socket"
    )
    parser.add_argument(
        "only", nargs="?", help="Case-insensitive filter for fixture names"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Print events for passing fixtures"
    )
    args = parser.parse_args()
    fixtures = json.loads(args.fixtures.read_text(encoding="utf-8"))
    fixtures.append(
        {
            "name": "a demo with native dialogs",
            "html": "<script>alert('Preview'); window.confirmed = confirm('Continue?'); window.print()</script>",
            "probe": "window.confirmed",
            "expect": {
                "console_errors": [],
                "page_errors": [],
                "failed_request_urls": [],
                "probe_result": False,
                "probed": True,
            },
        }
    )
    selected = [
        f
        for f in fixtures
        if not args.only or args.only.casefold() in f["name"].casefold()
    ]
    if not selected:
        parser.error("No fixture matches the filter")

    failed = 0
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), FixtureServer) as server,
        TemporaryDirectory() as temp,
    ):
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            engine = None
            for fixture in selected:
                events = []
                try:
                    if args.socket:
                        got = check_socket(args.target, fixture, origin)
                    else:
                        events = run(
                            args.target, fixture, origin, Path(temp) / "demo.html"
                        )
                        if engine is None:
                            engine = next(
                                event["text"]
                                for event in events
                                if event["kind"] == "engine"
                            )
                            print(f"WebKitGTK {engine}", flush=True)
                        if not any(
                            event["kind"] == "extension-ready" for event in events
                        ):
                            raise RuntimeError(
                                "The WebKit web-process extension did not start"
                            )
                        got = observed(events)
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                    failed += 1
                    print(f"ERROR {fixture['name']}\n{error}", flush=True)
                    continue
                want = expected(fixture, origin)
                if got == want:
                    print(f"PASS {fixture['name']}", flush=True)
                    if args.verbose:
                        print(json.dumps(events), flush=True)
                    continue
                failed += 1
                print(f"DIFF {fixture['name']}", flush=True)
                print(
                    json.dumps({"expected": want, "observed": got, "events": events}),
                    flush=True,
                )
        finally:
            server.shutdown()
            thread.join()
    print(
        f"{len(selected) - failed}/{len(selected)} fixture results matched after normalization."
    )
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
