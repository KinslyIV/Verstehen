import asyncio


def activate(ctx):
    running = False
    released = asyncio.Event()

    @ctx.expose
    def status(_):
        return running

    @ctx.expose
    async def release(_):
        released.set()
        return True

    def create_tools(turn):
        async def hold_for_steer() -> str:
            """Wait until the verification flow releases this tool."""
            nonlocal running
            released.clear()
            running = True
            try:
                await released.wait()
                return "The held tool finished."
            finally:
                running = False

        return [hold_for_steer]

    ctx.register_tools(["chat"], create_tools)
