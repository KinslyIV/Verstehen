import os
import sys

PTY_CHILD_FLAG = "--pty-child"


def exec_on_pty(argv: list[str]) -> None:
    """Make stdin the controlling terminal, then replace this process with the shell or agent."""
    os.login_tty(0)
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    exec_on_pty(sys.argv[1:])
