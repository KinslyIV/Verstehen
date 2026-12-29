# Invisible Hyprland for benchmarks

For a laptop where Hyprland is the only compositor. `start.sh NEW_SHORT_DIR` runs a second Hyprland
with no seat, no input, no Xwayland, and a private `HOME`, `XDG_RUNTIME_DIR` and D-Bus, so it
opens nothing in the real session. Then add the screen and point the harness at it:

```sh
r=$(mktemp -d /tmp/bh.XXXX); setsid nohup timeout 8h ./start.sh "$r" > "$r.log" 2>&1 &
XDG_RUNTIME_DIR="$r/runtime" hyprctl -i 0 output create headless BENCH
env -u DISPLAY -u HYPRLAND_INSTANCE_SIGNATURE WAYLAND_DISPLAY="$r/runtime/wayland-1" \
    make desktop-bench ARGS="selftest qt"
```

The harness runs under `dbus-run-session` if the app must not reach the real session bus.

- aquamarine's headless backend has no render node of its own, so `render_node.cpp` is preloaded
  into this Hyprland only. `BENCH_RENDER_NODE` picks the GPU (default `renderD129`, the AMD iGPU).
- Keep the directory name short: the IPC socket path has a length limit.
- `systemctl` and `dbus-update-activation-environment` are stubbed, so the real session's
  environment cannot be overwritten; calls are logged to `stubbed.log`.
