-- One invisible screen, 1920x1080 at scale 1 unless BENCH_MODE and BENCH_SCALE say otherwise;
-- nothing that animates or decorates.
hl.monitor({
    output = "",
    mode = os.getenv("BENCH_MODE") or "1920x1080@60",
    position = "0x0",
    scale = tonumber(os.getenv("BENCH_SCALE") or "1"),
})
hl.config({
    general = { gaps_in = 0, gaps_out = 0, border_size = 0 },
    decoration = { blur = { enabled = false }, shadow = { enabled = false } },
    animations = { enabled = false },
    -- Off unless BENCH_XWAYLAND=1, which the CEF comparison needs (CEF has no Wayland window).
    xwayland = { enabled = os.getenv("BENCH_XWAYLAND") == "1" },
    misc = { disable_hyprland_logo = true, disable_splash_rendering = true },
    ecosystem = { no_update_news = true, no_donation_nag = true },
    debug = { disable_logs = false },
})
