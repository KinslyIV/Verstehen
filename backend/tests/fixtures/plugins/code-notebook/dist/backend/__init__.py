def activate(ctx):
    async def open_notebook(title: str) -> str:
        """Announce a notebook with this title in the Notebook tab of the calling session."""
        call = await ctx.code_call()
        ctx.emit("notebook", {"sessionId": call.session_id, "title": title})
        return f"Notebook {title} is in the Notebook tab"

    ctx.register_tools(["code"], lambda turn: [open_notebook])
