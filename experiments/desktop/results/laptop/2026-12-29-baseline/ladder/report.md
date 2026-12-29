# Attribution ladder

Deltas are for attribution only: shared pages and allocators make them non-additive.

| step | runs | main PSS MB | tree PSS MB | tree RSS−shared MB | Δ tree PSS | not in PSS |
| --- | --- | --- | --- | --- | --- | --- |
| python | 5 | 4 (4–4) | 4 (4–4) | 3 (3–3) |  | – |
| backend-import | 5 | 120 (120–120) | 120 (120–120) | 109 (109–109) | +116 | – |
| backend-healthy | 5 | 128 (128–128) | 128 (128–128) | 115 (115–115) | +8 | – |
| pyside-import | 5 | 59 (59–59) | 59 (59–59) | 22 (22–22) | -69 | – |
| qt-window | 5 | 47 (47–47) | 47 (47–47) | 15 (15–15) | -12 | – |
| webengine-blank | 5 | 196 (195–202) | 298 (297–303) | 125 (125–131) | +250 | – |
| full-app | 5 | 375 (373–375) | 539 (534–543) | 325 (317–326) | +242 | – |
