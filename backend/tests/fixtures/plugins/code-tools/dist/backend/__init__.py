import asyncio


def log(ctx, text):
    with (ctx.data_directory / "events.txt").open("a") as stream:
        stream.write(text + "\n")


def activate(ctx):
    ctx.register_instructions(["code"], "Plugin rule: show notebooks beside the terminal.")

    def create(turn):
        assert turn.agent == "code" and turn.session_id is None

        async def where_am_i() -> str:
            """Say which Code session and project folder this call belongs to."""
            call = await ctx.code_call()
            return f"{call.session_id} {call.folder}"

        def echo(word: str, times: int = 1) -> str:
            """Repeat a word."""
            return " ".join([word] * times)

        async def wait_forever() -> str:
            """Wait until the plugin is disabled."""
            log(ctx, "waiting")
            try:
                await asyncio.sleep(3600)
            finally:
                log(ctx, "interrupted")
            return "never"

        async def explode() -> str:
            """Always fails."""
            raise RuntimeError("boom")

        async def start_late_task() -> str:
            """Start a task that asks for the calling session after this call ends."""

            async def later():
                await asyncio.sleep(0.05)
                try:
                    await ctx.code_call()
                    log(ctx, "late call resolved")
                except RuntimeError:
                    log(ctx, "late call refused")

            ctx.cleanup(asyncio.ensure_future(later()).cancel)
            return "started"

        return [where_am_i, echo, wait_forever, explode, start_late_task]

    ctx.register_tools(["code"], create)
    ctx.on("session-deleted", lambda session_id: log(ctx, f"deleted {session_id}"))

    @ctx.expose
    async def survivors(ids):
        return sorted(await ctx.existing_sessions(ids))

    @ctx.expose
    async def outside_a_tool():
        return (await ctx.code_call()).session_id

    @ctx.expose
    def keep():
        ctx.keep_alive()
