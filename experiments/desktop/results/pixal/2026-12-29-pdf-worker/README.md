# PDF worker trial on Pixal

The Qt backend-PDF phase runs against `e5756107` and the worker branch, with the same frontend
build, reader fixture, fake model replies, and Xvfb screen. The trial runs just the PDF phase and
uses its original typing, scrolling, job status check, and ten-second settle. Each result gets a
fresh app process and data directory. Memory is the sampled PSS plus SwapPss over the app's process
tree, in MiB. The harness samples every 500 ms.

## Python heartbeat

| Six-page render at 200 DPI | In-process | Worker |
| --- | ---: | ---: |
| Worst heartbeat interval | 1,373.47 ms | 5.17 ms |
| Worst delay beyond the 5 ms interval | 1,368.47 ms | 0.17 ms |
| Render wall time | 8.06 s | 6.54 s |

This single isolated render checks whether MuPDF holds up another Python thread. It excludes
Chromium and uses the same scan generator and PDF code on both sides.

## App during a PDF job

Qt, one job per run while the page is typed in and scrolled, two runs each.

| | Before | Worker |
| --- | ---: | ---: |
| p95 frame gap | 2,133 / 2,417 ms | 117 / 117 ms |
| p95 key delay | 1,051 / 1,215 ms | 154 / 154 ms |
| Frames drawn during the job | 36 / 35 | 975 / 1,000 |
| Job duration | 25.4 / 29.0 s | 52.1 / 57.0 s |
| Peak memory (MiB) | 1,191 / 1,220 | 1,185 / 1,207 |
| End of phase (MiB) | 1,012 / 909 | 848 / 875 |

The job takes twice as long here because Pixal draws in software: a window that keeps painting
uses the same four CPUs. Alone, the worker renders faster than the in-process code (above). Whether
the job slows down on a machine with a GPU is open until the laptop run.

## Design

| Process lifetime | Consequence |
| --- | --- |
| One process per operation | The OS reclaims memory after each call. Every probe, extraction and render pays interpreter and MuPDF startup. |
| One process per job | Reader tool calls reuse the process. It keeps native memory during model waits, and figures and notes need separate lifetime rules. Concurrent jobs also need a shared queue to keep PDF work serial. |
| One lazy process with a five-second idle exit | The reader, figure and notes calls share one serial queue. A burst pays for one child and the OS reclaims its memory after the last operation. A pause of five seconds between tool calls incurs another cold start. |

Five fresh workers took a median of 154.56 ms for their first probe and 1.62 ms for their
second. The lazy process amortizes that startup across the reader's short calls and can give
memory back during a long model wait. Five seconds allows a warm burst to reuse the child
before the harness's ten-second settle sample.

The parent resolves paths and does the same bounded reads and
change checks as before. It sends the captured bytes over an inherited Unix socket. The child
never opens a learner path, and replacing a source file after a figure snapshot leaves the
page and every crop based on that snapshot. The large buffers go straight through buffered
pickle streams without an intermediate serialized buffer. Transferring a snapshot still costs
an additional copy across process boundaries, including for each crop.

Cancellation and caller deadlines close the active connection and reap the child. An abrupt
child exit fails the in-flight call and a later call starts a replacement. Linux delivers
a parent-death signal even during rendering. On macOS, socket EOF lets the child exit once
an in-flight operation returns. The frozen app dispatches its worker before starting Qt.
The package self-check exercises PDF creation, opening and rendering through the same child.

## Verification

The source app passed 1,125 scoped backend tests. The worker tests compare reader text,
search results, PNG renders and crops against the in-process code. They also cover invalid
documents and pages, crash recovery, cancellation, caller deadlines, idle exit, and Linux
parent death. A startup-import regression test exercises successful and failed operations
and checks that PyMuPDF stays out of the parent.

The Linux PyInstaller build passed its offline `--self-check`, including a one-page PDF
render through the packaged child. Arch installation, macOS, real compositor measurements,
and real models were outside this Pixal trial.

## Reproduction

Run from the checkout being measured. For the baseline, use the trial script from the worker
checkout and point `PYTHONPATH` at the baseline checkout's `experiments/desktop` and
`backend/src`. Both runs on Pixal used the extracted XCB libraries in
`/tmp/dbench-xcb/root/usr/lib/x86_64-linux-gnu` via `LD_LIBRARY_PATH`.

```sh
QT_QPA_PLATFORM=xcb flock -w 900 /tmp/verstehen-heavy.lock timeout -k 10 150 \
  xvfb-run -a -s '-screen 0 1920x1080x24' backend/.venv/bin/python \
  experiments/desktop/pdf_worker_trial.py qt /tmp/pdf-trial/run
```

For the heartbeat, run `pdf_worker_trial.py in-process /tmp/pdf-trial/in-process.json` and
`pdf_worker_trial.py worker /tmp/pdf-trial/worker.json` on the worker checkout under the
same lock. Both render six pages of the harness scans at 200 DPI. A separate Python
thread ticks every 5 ms. The `startup` mode compares the first and second probe in each
of five fresh workers using the harness's smaller PDF.
