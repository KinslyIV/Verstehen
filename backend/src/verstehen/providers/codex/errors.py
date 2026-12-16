class CodexError(Exception):
    """A failure of Codex with a plain message for the learner.
    `code` is Codex's own error name, or the state of a Codex program that can't be used.
    """

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code


class CodexStopped(CodexError):
    def __init__(self) -> None:
        super().__init__("Codex stopped unexpectedly.")
