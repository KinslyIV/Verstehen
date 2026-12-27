import asyncio
import contextlib
from typing import Any, Literal

from pydantic import BaseModel, Field

from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.codex.adapter import CodexAccountAdapter, unavailable
from verstehen.providers.codex.binary import BinaryStatus
from verstehen.providers.codex.client import CodexProcess
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.service import TRANSIENT_STATE

START_SECONDS = 60.0
SIGN_IN_SECONDS = 15 * 60.0
CANCEL_SECONDS = 5.0
LOGIN_COMPLETED = "account/login/completed"


class CodexSignIn(BaseModel):
    """A device-code sign-in: the learner enters `user_code` at `verification_url`."""

    sign_in_id: str
    verification_url: str
    user_code: str = Field(repr=False)
    status: Literal["pending", "completed", "failed", "cancelled"] = "pending"
    error: str | None = None


class CodexStatus(BinaryStatus):
    installed: bool
    signed_in: bool
    sign_in: CodexSignIn | None = None


class CodexSignInBusy(Exception):
    pass


class CodexSignInService:
    """Run one device-code sign-in at a time and keep its latest status for Settings.
    Codex holds the login itself, so a sign-in ends with the process that started it.
    """

    def __init__(self, adapter: CodexAccountAdapter):
        self.adapter = adapter
        self.starting = asyncio.Lock()
        self.sign_in: CodexSignIn | None = None
        self.process: CodexProcess | None = None
        self.task: asyncio.Task[None] | None = None
        self.outcomes: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        adapter.client.on_account_event = self.account_event

    def account_event(self, method: str, params: dict[str, Any]) -> None:
        if method == LOGIN_COMPLETED:
            self.outcomes.put_nowait(params)

    @property
    def pending(self) -> CodexSignIn | None:
        sign_in = self.sign_in
        return sign_in if sign_in and sign_in.status == "pending" else None

    async def binary_status(self) -> CodexStatus:
        """The installed Codex and its login, without starting Codex."""
        status = await self.adapter.status()
        return CodexStatus(
            **status.model_dump(),
            installed=status.state != "not_installed",
            signed_in=self.adapter.signed_in,
            sign_in=self.pending,
        )

    async def start(self) -> CodexSignIn:
        if self.starting.locked() or self.pending:
            raise CodexSignInBusy("A Codex sign-in is already pending.")
        async with self.starting:
            outcomes = self.outcomes = asyncio.Queue()
            try:
                async with asyncio.timeout(START_SECONDS):
                    process = await self.adapter.client.connect()
                    started = await process.start_device_login()
            except CodexError as error:
                raise unavailable(error) from error
            except TimeoutError as error:
                raise AccountUnavailable(
                    "Codex did not start the sign-in in time.", TRANSIENT_STATE
                ) from error
            process.reader.add_done_callback(lambda _: outcomes.put_nowait(None))
            sign_in = CodexSignIn(
                sign_in_id=started["loginId"],
                verification_url=started["verificationUrl"],
                user_code=started["userCode"],
            )
            self.sign_in, self.process = sign_in, process
            process.hold()
            self.task = asyncio.create_task(self.finish(sign_in, process, outcomes))
            self.task.add_done_callback(lambda _: process.release())
            return sign_in

    async def finish(
        self,
        sign_in: CodexSignIn,
        process: CodexProcess,
        outcomes: asyncio.Queue[dict[str, Any] | None],
    ) -> None:
        """Wait for Codex to report this sign-in, then make the new login's models available."""
        try:
            async with asyncio.timeout(SIGN_IN_SECONDS):
                outcome = await outcomes.get()
                while outcome and outcome.get("loginId") != sign_in.sign_in_id:
                    outcome = await outcomes.get()
        except TimeoutError:
            sign_in.status = "failed"
            sign_in.error = "The Codex sign-in expired. Start again."
            await self.cancel_login(process, sign_in)
            return
        if outcome is None:
            sign_in.status = "failed"
            sign_in.error = "Codex stopped during the sign-in. Start again."
        elif outcome.get("success"):
            self.adapter.invalidate()
            sign_in.status = "completed"
        else:
            sign_in.status = "failed"
            sign_in.error = outcome.get("error") or "Codex sign-in failed. Start again."

    async def cancel_login(self, process: CodexProcess, sign_in: CodexSignIn) -> None:
        with contextlib.suppress(CodexError, TimeoutError):
            async with asyncio.timeout(CANCEL_SECONDS):
                await process.cancel_login(sign_in.sign_in_id)

    def status(self, sign_in_id: str) -> CodexSignIn | None:
        sign_in = self.sign_in
        return sign_in if sign_in and sign_in.sign_in_id == sign_in_id else None

    async def cancel(self, sign_in_id: str) -> CodexSignIn | None:
        """Stop a pending sign-in; one that already ended keeps its outcome."""
        sign_in = self.status(sign_in_id)
        if sign_in is None or sign_in.status != "pending":
            return sign_in
        sign_in.status = "cancelled"
        await self.close()
        if self.process is not None:
            await self.cancel_login(self.process, sign_in)
        return sign_in

    async def sign_out(self) -> None:
        if self.pending:
            await self.cancel(self.pending.sign_in_id)
        await self.adapter.sign_out()

    async def close(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
