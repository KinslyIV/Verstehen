# Invisible Hyprland for benchmarks

For a laptop where Hyprland is the only compositor. `start.sh NEW_SHORT_DIR` runs a second Hyprland
with no seat, no input, no Xwayland, and a private `HOME`, `XDG_RUNTIME_DIR` and D-Bus, so it
opens nothing in the real session. Then add the screen and point the harness at it:

```sh
r=$(mktemp -d /tmp/bh.XXXX)
./up.sh "$r"                       # compositor, 1920x1080@60 scale 1 screen, private D-Bus
./on.sh "$r" make desktop-bench ARGS="selftest qt"
./on.sh "$r" env PYTHONPATH=experiments/desktop uv run --project backend --no-sync \
    python experiments/desktop/scripts/headless_hyprland/probe.py "$r" qt probe.json
./down.sh "$r"
```

- `on.sh` sets `WAYLAND_DISPLAY` to the private socket, unsets `DISPLAY` and the Hyprland
  signature, and keeps the real `XDG_RUNTIME_DIR`, which `systemd-run --user` needs.
- The private D-Bus (`bus.conf`) activates no services, so no portal starts and no dialog can
  reach the real session. An activating bus started a second portal stack on each run.
- aquamarine's headless backend has no render node of its own, so `render_node.cpp` is preloaded
  into this Hyprland only. `BENCH_RENDER_NODE` picks the GPU (default `renderD129`, the AMD iGPU).
- Keep the directory name short: the IPC socket path has a length limit.
- `systemctl` and `dbus-update-activation-environment` are stubbed, so the real session's
  environment cannot be overwritten; calls are logged to `stubbed.log`.
- `probe.py` starts a variant once and records what the app got: GPU, WebGL renderer, frame rate,
  whether its window is native Wayland, and the full command line of every process.
