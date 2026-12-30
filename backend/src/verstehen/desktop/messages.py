"""What the window and its server process say to each other: one JSON object per line."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class DemoRun(Message):
    method: Literal["demo-run"] = "demo-run"
    html: str
    probe: str | None = None


class PickFolder(Message):
    method: Literal["pick-folder"] = "pick-folder"


class PickFiles(Message):
    method: Literal["pick-files"] = "pick-files"


class OpenNote(Message):
    method: Literal["open-note"] = "open-note"


class CreateNote(Message):
    method: Literal["create-note"] = "create-note"


class ShowFolder(Message):
    method: Literal["show-folder"] = "show-folder"
    path: str


Call = Annotated[
    DemoRun | PickFolder | PickFiles | OpenNote | CreateNote | ShowFolder,
    Field(discriminator="method"),
]


class Start(Message):
    """The window's first message: what the server must not get from argv or the environment."""

    type: Literal["start"] = "start"
    token: str = Field(repr=False)


class Response(Message):
    type: Literal["response"] = "response"
    id: int
    result: JsonValue


class Failure(Message):
    type: Literal["failure"] = "failure"
    id: int
    reason: str


class Cancelled(Message):
    """The window gave up on a request, for example because it is closing."""

    type: Literal["cancelled"] = "cancelled"
    id: int


class Ready(Message):
    type: Literal["ready"] = "ready"


class StartFailed(Message):
    type: Literal["start-failed"] = "start-failed"
    reason: str


class Request(Message):
    type: Literal["request"] = "request"
    id: int
    call: Call


class Cancel(Message):
    type: Literal["cancel"] = "cancel"
    id: int


ToServer = Start | Response | Failure | Cancelled
ToWindow = Ready | StartFailed | Request | Cancel

TO_SERVER: TypeAdapter[ToServer] = TypeAdapter(
    Annotated[ToServer, Field(discriminator="type")]
)
TO_WINDOW: TypeAdapter[ToWindow] = TypeAdapter(
    Annotated[ToWindow, Field(discriminator="type")]
)
