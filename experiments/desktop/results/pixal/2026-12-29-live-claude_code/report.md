# Live: claude_code on qt · 2026-12-29T17:33:20+0000

Model `haiku`, thinking `low`.

| step | result | s | app work s | provider wait s |
|---|---|---|---|---|
| lesson turn | a question from the teacher: not seen within 180 s | 186.1 | 31.0 | 155.1 |
| answer | cannot click [data-testid="question-dock"] button Submit answer: not found | 30.1 | 0.8 | 29.2 |
| side question | ok | 4.8 | 4.3 | 0.5 |
| pdf and demo jobs | ok | 43.3 | 38.7 | 4.5 |
| pdf card | ok | 0.0 | 0.0 | 0.0 |
| demo card | ok | 0.0 | 0.0 | 0.0 |

| job | status | s | tools seen | error |
|---|---|---|---|---|
| demo | done | 19.1 |  |  |
| pdf | done | 19.1 | pdf_info, pdf_render |  |

| role | requests | input tokens | output tokens |
|---|---|---|---|
| title | 1 | 752 | 9 |
| teacher | 6 | 154980 | 3121 |
| sideQuestion | 1 | 2960 | 36 |
| pdfReader | 3 | 17535 | 1461 |
| demoBuilder | 2 | 6504 | 1946 |

| provider process | peak MB | CPU s | alive 30 s after | survived app close |
|---|---|---|---|---|
| `agy acp --agent` | 243.5 | 0.48 | False | False |
| `claude -p --input-format` | 26.9 | 0.0 | False | False |
| `claude -p --input-format` | 53.5 | 0.17 | False | False |
| `claude --output-format stream-json` | 61.3 | 0.46 | False | False |
| `claude --output-format stream-json` | 65.0 | 0.44 | False | False |
| `claude --output-format stream-json` | 68.4 | 0.42 | False | False |
| `claude --output-format stream-json` | 56.5 | 0.37 | False | False |
| `claude --output-format stream-json` | 71.6 | 0.42 | False | False |
| `claude --output-format stream-json` | 68.6 | 0.37 | False | False |
| `claude --output-format stream-json` | 65.6 | 0.32 | False | False |
| `claude --output-format stream-json` | 70.3 | 0.38 | False | False |
| `claude --output-format stream-json` | 72.5 | 0.36 | False | False |
| `claude --output-format stream-json` | 58.3 | 0.38 | False | False |
| `claude --output-format stream-json` | 59.2 | 0.39 | False | False |
| `claude --output-format stream-json` | 57.7 | 0.32 | False | False |
| `claude --output-format stream-json` | 66.1 | 0.37 | False | False |
| `claude --output-format stream-json` | 53.6 | 0.3 | False | False |
| `claude --output-format stream-json` | 59.4 | 0.35 | False | False |
| `claude --output-format stream-json` | 58.4 | 0.34 | False | False |
| `claude --output-format stream-json` | 73.2 | 0.43 | False | False |
| `claude --output-format stream-json` | 61.7 | 0.36 | False | False |
| `claude --output-format stream-json` | 67.0 | 0.42 | False | False |
| `claude --output-format stream-json` | 73.2 | 0.43 | False | False |

App peak 867 MB, provider processes peak 244 MB (PSS + SwapPss, sampled).
Errors in the app log: 2.
Provider wait is each step's time minus the time the app's processes were computing (at most one core). Repainting while waiting counts as computing, so do not rely on this split under software rendering.
