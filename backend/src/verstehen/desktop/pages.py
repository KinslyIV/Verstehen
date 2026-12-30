import html
from pathlib import Path

PAGE_STYLE = (
    "body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;"
    "background:#09090b;color:#fafafa;font:16px system-ui,sans-serif;text-align:center}"
    "p{color:#a1a1aa;font-size:14px;line-height:1.5;max-width:28rem}h1{font-size:18px}"
    "a{display:inline-block;color:#fafafa;background:#27272a;border-radius:6px;"
    "padding:8px 20px;font-size:14px;text-decoration:none}"
)


def failure_page(reason: str, log_path: Path) -> str:
    message = html.escape(f"The server didn't start: {reason}. See {log_path}")
    return (
        f"<style>{PAGE_STYLE}</style><div role='alert'><h1>Verstehen couldn't start</h1>"
        f"<p>{message}</p><p>Close this window and open Verstehen again.</p></div>"
    )


def stopped_page(url: str) -> str:
    return (
        f"<style>{PAGE_STYLE}</style><div role='alert'><h1>The page stopped working</h1>"
        "<p>Changes that had not been saved yet may be lost.</p>"
        f"<a href='{html.escape(url)}'>Reload</a></div>"
    )


def server_stopped_page(detail: str, url: str) -> str:
    """The server process is gone; the window restarts it when the link is followed."""
    return (
        f"<style>{PAGE_STYLE}</style><div role='alert'><h1>The server stopped</h1>"
        f"<p>{html.escape(detail)}</p>"
        f"<a href='{html.escape(url)}'>Reload</a></div>"
    )
