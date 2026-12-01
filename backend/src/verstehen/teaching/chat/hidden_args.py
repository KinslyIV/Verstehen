"""Hide the secrets an MCP server's arguments carry from the model and the proposal card."""

from collections.abc import Sequence

HIDDEN = "<hidden>"
SECRET_FLAGS = ("--api-key", "--apikey", "--token", "--secret", "--password")


def secret_prefixes(args: Sequence[str]) -> dict[int, str]:
    """Each argument holding a secret, by index, with the `--flag=` part that stays visible."""
    prefixes: dict[int, str] = {}
    for index, arg in enumerate(args):
        flag, separator, _ = arg.partition("=")
        if index and args[index - 1].lower() in SECRET_FLAGS:
            prefixes[index] = ""
        elif separator and flag.lower() in SECRET_FLAGS:
            prefixes[index] = flag + separator
    return prefixes


def hide_args(args: Sequence[str]) -> list[str]:
    prefixes = secret_prefixes(args)
    return [
        prefixes[index] + HIDDEN if index in prefixes else arg
        for index, arg in enumerate(args)
    ]


def restore_args(proposed: Sequence[str], saved: Sequence[str]) -> list[str]:
    """The proposed arguments with saved secrets put back for their placeholders. With
    saved secrets, secret flags keep order and side of `--`, and every secret stays hidden.
    """
    kept = secret_prefixes(saved)
    slots = secret_prefixes(proposed)
    shown = hide_args(saved)
    if kept and (
        secret_flags(proposed) != secret_flags(shown)
        or flagged(proposed, proposed, slots) != flagged(saved, shown, kept)
    ):
        raise ValueError(
            "This server has hidden argument values. In args, keep each one exactly as "
            f"read_mcp_servers shows it ({HIDDEN} after the same flag, in the same order) "
            "and don't add, drop, or move any secret flag, even one without a value, "
            "including to the other side of a bare --. "
            "The learner changes them in the plugin's settings."
        )
    placeholders = slots if kept else {}
    if any(HIDDEN in arg for i, arg in enumerate(proposed) if i not in placeholders):
        raise ValueError(
            f"{HIDDEN} only stands for a saved hidden value where read_mcp_servers shows it."
        )
    restored = list(proposed)
    for slot, source in zip(placeholders, kept):
        restored[slot] = saved[source]
    return restored


def secret_flags(args: Sequence[str]) -> list[tuple[str, bool]]:
    """Every secret flag in order, with its `=` when inline, and whether it follows `--`."""
    end_of_options = args.index("--") if "--" in args else len(args)
    return [
        (flag + separator, index > end_of_options)
        for index, (flag, separator, _) in enumerate(arg.partition("=") for arg in args)
        if flag.lower() in SECRET_FLAGS
    ]


def flagged(
    args: Sequence[str], values: Sequence[str], prefixes: dict[int, str]
) -> list[tuple[str, str]]:
    """Each secret argument's value, after its separate flag unless the flag is inline."""
    return [
        ("" if prefix else args[index - 1], values[index])
        for index, prefix in prefixes.items()
    ]
