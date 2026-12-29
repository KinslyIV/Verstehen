# Split Qt: the server in a child process

Pixal, 29 December 2026. Headless, software rendering, shared machine: these numbers check the
prototype and the harness. Decisions need the Arch laptop (see [the charter](../../../README.md)).

Run with `python -m verstehen.desktop.split`. The shipping desktop is still the default and behaves
as before.

## Design

- The **shell** process has the Qt window, WebEngine, native dialogs and the demo verifier. It binds
  and listens on the port, starts the backend, and keeps the socket across restarts.
- The **backend** is `python -m verstehen.desktop.split.backend <channel fd> <listener fd>`. The
  token is the first message on the channel, never argv or the environment.
- The **channel** is a socketpair carrying one pydantic-validated JSON object per line, with request
  ids, cancel, failure and shutdown. It imports no Qt, so another shell can reuse `host.py`.
- **Lifetime:** EOF on the channel stops the backend (`os._exit` after 10 s if shutdown hangs). On
  quit the shell sends `shutdown`, waits 10 s, then kills its own child.
- **Crash:** the page is blanked and a native overlay offers "Restart". Requests queued on the port
  meanwhile are dropped, so nothing replays. The page reloads at the same URL.

## Numbers

Memory and startup: five alternating launches each, idle 30 s, PSS of the whole tree in one sample,
`--disable-gpu --no-sandbox` (sandboxed renderers can't be read here). Raw: `memory-startup.json`.

| Median | Single process | Split |
|---|---|---|
| Total PSS | 446.5 MiB | 438.3 MiB |
| Python process(es) | 291.0 MiB | shell 151.7 + backend 132.3 = 284.0 MiB |
| Server ready | 3.22 s | 3.05 s |
| Page's first API request | 4.43 s | 4.06 s |

At this idle checkpoint the split tree was smaller in all five pairs, by 6.2 to 14.9 MiB. This does
not isolate the second interpreter's cost, nor show peak or retained memory under load. "Server
ready" is Uvicorn's startup log line, which precedes the first successful health request. One extra sample showed 197 MiB anonymous memory
in the single process against 70 + 119 = 189 MiB split; why is not established.

A backend-only restart on a quiet machine: 2.1–2.5 s to ready, 0.8 s to stop (four runs).

Qt timer lateness: a 10 ms single-shot timer re-armed in its callback, ten ~1 s burns per cell.
Raw: `responsiveness.json`.

| Server busy with | Single: median / max late | callbacks | Split: median / max late | callbacks |
|---|---|---|---|---|
| nothing | 0.29 / 19 ms | 98 of 100 | 0.30 / 1.1 ms | 98 of 100 |
| a pure-Python loop | **5.2** / 27 ms | 67 of 100 | 0.09 / 1.0 ms | 100 of 100 |
| one call holding the GIL | **110 / 828 ms** | 3 of 70 | 0.10 / 1.0 ms | 78 of 78 |

The GIL-holding call recalibrates per request, so its median length differed: 0.70 s single, 0.78 s
split. The gap in lateness is real for this synthetic load; its size for real jobs is unknown.
This measures Python callbacks only. Input and frame latency in the page were not measured. The
shell's 50 ms signal heartbeat is such a callback, so a GIL-holding call should stall the Qt UI
thread today; that is an inference. Whether any real backend work holds the GIL that long was not
checked.

## Evidence

`make check AREA='shell jobs' SLOW=1`: 596 backend and 199 frontend tests pass.

| Claim | Test (`backend/tests/shell/`) |
|---|---|
| `kill -9` backend: overlay, no auto restart, same port and URL, draft kept; failed restart says why | `test_split_desktop.py` recovery |
| `kill -9` renderer: shell and backend live, a reload restores the draft, the window closes | `test_split_desktop.py` recovery, dead renderer |
| `kill -9` shell, also during startup: no process left | `test_split_desktop.py`, `test_split_process.py` |
| SIGTERM, group SIGTERM and SIGINT, quit during startup | the same two files |
| Queued requests are not replayed (fails if the drain is removed) | `test_split_process.py` |
| Token not in argv, descendant environments or logs; no descendant holds either socket | `test_split_process.py` |
| Port taken, hung child, child that can't start | `test_split_process.py` |
| Cancelled picker; demo check running at shutdown | `test_split_desktop.py` recovery |
| The 25 demo fixtures match through the channel | `jobs/test_demo_runners.py` |
| The shell imports no FastAPI, pydantic_ai, PyMuPDF or stores; the channel imports no Qt | `test_split_channel.py` |

## Found on the way

- **Shipping app:** after the renderer dies, the window can't be closed and SIGTERM does not quit
  it: closing waits for the dead page to save notes. Confirmed with a probe. The split shell avoids
  it; the shipping shell is unchanged.
- **Shipping app:** `DesktopServer` binds port 28420 but listens only after importing the app.
  Another process can bind and listen on it meanwhile, and the server then fails to start. Two
  instances starting together can do this. The two-socket behaviour is confirmed; it is the likely
  cause of one failure of the shipping shell's test while my parallel tests used that port, not
  reproduced in the suite. My tests now use other ports.
- Fixed here before commit: an orphaned backend when the shell died before the channel threads had
  started, and a quit during a slow startup that ran into the 10 s kill.

## Limits

- POSIX only (`pass_fds`, process groups). macOS should work but was not run. Windows needs
  `socket.share` and handle inheritance, not written.
- The packaged app can't start the child: PyInstaller has no `python -m`; it needs an entry flag
  like the terminal's `PTY_CHILD_FLAG`.
- A backend crash still loses the running turn, terminals and unsaved editor text.
- A hung but living backend is not detected.
- A request that connects after the restart drains the socket, but before the new backend accepts, is
  run by the new backend.
- A Marimo package install running when the backend dies keeps running in its own session and holds
  the notebook lock, so the new backend can refuse notebooks until it ends.
- A native dialog that is open when the backend dies stays open; its answer is ignored.
- After a renderer crash the page stays blank, as today.
- After `kill -9` of the backend, shell terminals were gone. Provider CLIs and MCP servers were not
  checked.
- The "Restart" overlay is a Qt widget: no verify flow or feature-map entry covers it.
