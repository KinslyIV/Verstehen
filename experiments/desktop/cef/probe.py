import argparse
import json
import os
import signal
import sys
import tempfile
from pathlib import Path

from cefpython3 import cefpython as cef
from pss import snapshot


class SandboxSwitches(dict):
    """Suppress the pinned wheel's implicit Linux switch before CEF initializes."""

    def setdefault(self, key, value=None):
        if key == "no-sandbox":
            cef.g_commandLineSwitches = dict(self)
            return None
        return super().setdefault(key, value)


class Probe:
    def __init__(self, browser, hold):
        self.browser = browser
        self.sampled = False
        self.hold = hold

    def OnLoadEnd(self, browser, frame, http_code):
        if not frame.IsMain():
            return
        print(f"load {frame.GetUrl()} status={http_code}", flush=True)
        if frame.GetUrl() == "chrome://sandbox/":
            frame.ExecuteJavascript("reportSandbox(document.body.innerText)")
        elif frame.GetUrl() == "about:blank" and not self.sampled:
            self.sampled = True
            cef.PostDelayedTask(cef.TID_UI, 3000, self.sample_blank)

    def sample_blank(self):
        print(json.dumps(snapshot(os.getpid()), indent=2), flush=True)
        self.browser.LoadUrl("chrome://sandbox/")
        if not self.hold:
            cef.PostDelayedTask(cef.TID_UI, 4000, self.browser.CloseBrowser, True)

    def report_sandbox(self, body):
        print("chrome://sandbox body:", body, flush=True)

    def OnBeforeClose(self, browser):
        cef.QuitMessageLoop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ozone", choices=("x11", "wayland"), default="x11")
    parser.add_argument("--no-sandbox-value", choices=("false", "none"))
    parser.add_argument("--enable-sandbox", action="store_true")
    parser.add_argument("--hold", action="store_true")
    parser.add_argument("--namespace-only", action="store_true")
    args = parser.parse_args()
    if args.enable_sandbox and args.no_sandbox_value is not None:
        parser.error("--enable-sandbox cannot be combined with --no-sandbox-value")
    sys.argv[1:] = []
    if args.enable_sandbox:
        if cef.GetVersion()["version"] != "147.0.dev1324":
            parser.error("--enable-sandbox uses a private hook for v147.0.dev1324")
        cef.g_commandLineSwitches = SandboxSwitches(cef.g_commandLineSwitches)
    switches = {"ozone-platform": args.ozone, "js-flags": "--expose-gc"}
    if args.no_sandbox_value is not None:
        switches["no-sandbox"] = (
            None if args.no_sandbox_value == "none" else args.no_sandbox_value
        )
    if args.namespace_only:
        switches["disable-setuid-sandbox"] = ""
    with tempfile.TemporaryDirectory(prefix="cef-probe-") as directory:
        print(sys.version, cef.GetVersion(), flush=True)
        settings = {
            "root_cache_path": directory,
            "log_file": str(Path(directory) / "cef.log"),
            "remote_debugging_port": int(
                os.environ.get("QTWEBENGINE_REMOTE_DEBUGGING", -1)
            ),
            "context_menu": {"external_browser": False, "devtools": False},
        }
        cef.Initialize(settings=settings, switches=switches)
        browser = cef.CreateBrowserSync(url="", window_title="Verstehen CEF probe")
        if browser is None:
            raise RuntimeError("CEF did not create a browser")
        print(f"window handle={browser.GetWindowHandle():#x}", flush=True)
        probe = Probe(browser, args.hold)
        browser.SetClientCallback("OnLoadEnd", probe.OnLoadEnd)
        browser.SetClientCallback("OnBeforeClose", probe.OnBeforeClose)
        bindings = cef.JavascriptBindings()
        bindings.SetFunction("reportSandbox", probe.report_sandbox)
        browser.SetJavascriptBindings(bindings)
        stopping = False

        def stop(*_):
            nonlocal stopping
            stopping = True

        def heartbeat():
            if stopping:
                browser.CloseBrowser(True)
            else:
                cef.PostDelayedTask(cef.TID_UI, 100, heartbeat)

        signal.signal(signal.SIGTERM, stop)
        cef.PostTask(cef.TID_UI, heartbeat)
        if not args.hold:
            cef.PostDelayedTask(cef.TID_UI, 15000, browser.CloseBrowser, True)
        browser.LoadUrl("about:blank")
        cef.MessageLoop()
        cef.Shutdown()


if __name__ == "__main__":
    main()
