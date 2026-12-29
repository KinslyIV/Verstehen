import ctypes


def resize_window(window, width, height):
    """Resize the native top-level X11 window owned by CEF."""
    xlib = ctypes.CDLL("libX11.so.6")
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XResizeWindow.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_uint,
        ctypes.c_uint,
    ]
    xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    if not (display := xlib.XOpenDisplay(None)):
        raise RuntimeError("CEF needs an X11 or XWayland display")
    try:
        xlib.XResizeWindow(display, window, width, height)
    finally:
        xlib.XCloseDisplay(display)
