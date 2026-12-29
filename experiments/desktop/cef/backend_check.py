import json
import os

import httpx2

from verstehen.config import TOKEN_COOKIE
from verstehen.desktop.server import DesktopServer


def main():
    os.environ["VERSTEHEN_DATA_DIR"]
    os.environ["VERSTEHEN_FAKE_MODEL_SCRIPT"]
    server = DesktopServer(lambda: None)
    try:
        server.start()
        server.wait_until_healthy()
        origin = f"http://127.0.0.1:{server.port}"
        with httpx2.Client(base_url=origin, trust_env=False, timeout=15) as client:
            unauthorized = client.get("/api/sessions").status_code
            client.cookies.set(TOKEN_COOKIE, server.token)
            spa = client.get("/").status_code
            healthy = client.get("/api/health").status_code
            client.patch(
                "/api/settings",
                json={
                    "models": {
                        "strong": {"account": "fake", "model": "fake"},
                        "cheap": {"account": "fake", "model": "fake-title"},
                        "vision": {"account": "fake", "model": "fake"},
                    }
                },
            ).raise_for_status()
            created = client.post("/api/sessions", json={})
            created.raise_for_status()
            session = created.json()["id"]
            sent = client.post(
                f"/api/sessions/{session}/input",
                json={"type": "text", "text": "Teach me derivatives"},
            )
            sent.raise_for_status()
            with client.stream("GET", f"/api/sessions/{session}/stream") as stream:
                stream.raise_for_status()
                question = any(
                    "What is the slope of a horizontal line?" in line
                    for line in stream.iter_lines()
                )
            assert (unauthorized, spa, healthy, question) == (403, 200, 200, True)
            print(
                json.dumps(
                    {
                        "spa": spa,
                        "unauthenticated_sessions": unauthorized,
                        "authenticated_health": healthy,
                        "fixture_question_present": question,
                    }
                )
            )
    finally:
        server.stop()


if __name__ == "__main__":
    main()
