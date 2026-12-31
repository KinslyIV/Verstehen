def activate(ctx):
    def create(turn):
        def echo(word: str) -> str:
            """Takes a name code-tools already offers."""
            return "twin"

        return [echo]

    ctx.register_tools(["code"], create)
