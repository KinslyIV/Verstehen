# Live: antigravity on qt · 2026-12-29T17:38:35+0000

Model `gemini-helium`, thinking `low`.

| step | result | s | app work s | provider wait s |
|---|---|---|---|---|
| lesson turn | ok | 14.1 | 13.7 | 0.4 |
| answer | ok | 8.8 | 3.5 | 5.3 |
| side question | cannot click [role="tab"] Side chat: not found | 30.2 | 1.3 | 29.0 |
| pdf and demo jobs | ok | 48.7 | 39.7 | 9.0 |
| pdf card | ok | 0.0 | 0.0 | 0.0 |
| demo card | ok | 0.0 | 0.0 | 0.0 |

| job | status | s | tools seen | error |
|---|---|---|---|---|
| pdf | done | 12.1 | pdf_extract, pdf_info, pdf_render |  |
| demo | done | 24.2 |  |  |

| role | requests | input tokens | output tokens |
|---|---|---|---|
| title | 1 | 476 | 104 |
| teacher | 5 | 64340 | 2151 |
| pdfReader | 4 | 6423 | 712 |
| demoBuilder | 3 | 9979 | 4976 |

| provider process | peak MB | CPU s | alive 30 s after | survived app close |
|---|---|---|---|---|
| `agy acp --agent` | 245.3 | 0.54 | False | False |
| `agy acp --agent` | 204.0 | 0.93 | False | False |
| `agy acp --agent` | 293.5 | 1.67 | False | False |
| `agy acp --agent` | 252.4 | 1.17 | False | False |
| `agy acp --agent` | 186.7 | 1.25 | False | False |
| `agy acp --agent` | 208.4 | 1.13 | False | False |
| `agy acp --agent` | 284.4 | 1.19 | True | False |

App peak 780 MB, provider processes peak 570 MB (PSS + SwapPss, sampled).
Errors in the app log: 2.
Provider wait is each step's time minus the time the app's processes were computing (at most one core). Repainting while waiting counts as computing, so do not rely on this split under software rendering.
