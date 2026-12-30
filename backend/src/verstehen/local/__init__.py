"""The private local backend that the desktop window and external agents share. POSIX only."""

# The packaged app runs itself again with this flag to be the backend process.
BACKEND_FLAG = "--local-backend"

# The window's cookie that says which of several windows a request came from.
WINDOW_COOKIE = "verstehen_window"

# The backend's exit code when another one already owns the data directory.
ALREADY_RUNNING_EXIT_CODE = 3

STOP_TIMEOUT_SECONDS = 10
