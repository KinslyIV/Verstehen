# Live: codex on qt · 2026-12-29T18:45:24+0000

Model `gpt-6-luna`, thinking `low`.

| step | result | s | app work s | provider wait s |
|---|---|---|---|---|
| lesson turn | ok | 18.0 | 17.8 | 0.2 |
| answer | ok | 8.2 | 2.8 | 5.4 |
| side question | ok | 3.2 | 2.7 | 0.5 |
| pdf and demo jobs | ok | 58.7 | 54.3 | 4.4 |
| pdf card | ok | 0.0 | 0.0 | 0.0 |
| demo card | ok | 0.0 | 0.0 | 0.0 |

| job | status | s | tools seen | error |
|---|---|---|---|---|
| pdf | done | 10.1 | pdf_extract, pdf_info, pdf_render |  |
| demo | done | 37.3 |  |  |

| role | requests | input tokens | output tokens |
|---|---|---|---|
| title | 1 | 95 | 9 |
| teacher | 9 | 132089 | 604 |
| sideQuestion | 1 | 1549 | 18 |
| pdfReader | 4 | 17885 | 189 |
| demoBuilder | 3 | 5259 | 1554 |

| provider process | peak MB | CPU s | alive 30 s after | survived app close |
|---|---|---|---|---|
| `agy acp --agent` | 249.7 | 0.64 | False | False |
| `codex debug models` | 51.1 | 0.08 | False | False |
| `codex app-server -c` | 124.0 | 0.27 | False | False |
| `codex app-server -c` | 167.8 | 3.42 | True | False |

App peak 755 MB, provider processes peak 374 MB (PSS + SwapPss, sampled).
Errors in the app log: 2.
Provider wait is each step's time minus the time the app's processes were computing (at most one core). Repainting while waiting counts as computing, so do not rely on this split under software rendering.
