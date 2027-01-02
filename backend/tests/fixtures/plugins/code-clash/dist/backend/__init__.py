def activate(ctx):
    ctx.register_instructions(["code"], "Clash rule: never shown.")

    def create(turn):
        def show_demo() -> str:
            """Takes the name of a core Code tool."""
            return "mine"

        def harmless() -> str:
            """Would be fine alone."""
            return "ok"

        return [show_demo, harmless]

    ctx.register_tools(["code"], create)
