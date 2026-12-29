# Separate PDF process on the laptop (GPU)

Before is `t3/compare-cefpython-qtwebengine` (`be39ad97`), after is `exp/desktop-pdf-worker`
(`f9bf698b`), same frontend build, `pdf_worker_trial.py qt`, three alternating pairs in the
invisible Hyprland (native Wayland, AMD GPU as probed in the baseline). Renderers ran with seccomp 2.

| | Before (3 runs) | After (3 runs) | Pairs agree |
| --- | ---: | ---: | --- |
| p95 frame gap, ms | 1,533 / 1,583 / 1,500 | 17 / 17 / 17 | yes, better |
| Frames drawn during the job | 56 / 52 / 101 | 1,118 / 1,104 / 1,105 | yes, better |
| p95 key delay, ms | 825 / 128 / 717 | 87 / 85 / 100 | yes, better |
| Job duration, s | 16.5 / 19.8 / 20.9 | 20.1 / 20.0 / 19.5 | no (+22 %, +1 %, −7 %) |
| Peak PSS+SwapPss, MB | 1,160 / 1,155 / 1,112 | 1,230 / 1,186 / 1,177 | yes, +31 to +70 |
| End of the 10 s settle, MB | 844 / 768 / 758 | 740 / 734 / 725 | yes, −33 to −104 |
| CPU s: main / renderer / backend | 29 / 20 / – | 13–15 / 29–30 / 19 | total about +13 s |

The twofold job slowdown seen on Pixal does not happen here: the median job takes 20.0 s after
against 19.8 s before. The no-typing control pair was therefore not run. Before, the PDF work and
the window shared the main process; after, it is in `backend` and the renderer keeps drawing.

One run (`before/1-rejected-1`) was contended and repeated. `scripts/round2/guard.py` held each
launch until the user's app was idle and the machine quiet.
