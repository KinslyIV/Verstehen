"""What the backend and its windows and clients say to each other: one JSON object per line."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class DemoRun(Message):
    method: Literal["demo-run"] = "demo-run"
    html: str
    probe: str | None = None
    sandboxed: bool = False
    screenshot: bool = False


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


class InspectLesson(Message):
    method: Literal["inspect-lesson"] = "inspect-lesson"
    session_id: str
    screenshot: bool = False


class RaiseWindow(Message):
    """Show the window in front; `activation_token` lets a Wayland compositor allow it."""

    method: Literal["raise-window"] = "raise-window"
    activation_token: str | None = None


class CloseWindow(Message):
    """Close the window as its close button does. Answers False if unsaved notes keep it."""

    method: Literal["close-window"] = "close-window"


Call = Annotated[
    DemoRun
    | PickFolder
    | PickFiles
    | OpenNote
    | CreateNote
    | ShowFolder
    | InspectLesson
    | RaiseWindow
    | CloseWindow,
    Field(discriminator="method"),
]


class Hello(Message):
    """The first message of a connection. A window stays connected; a client leaves at once.
    A window sends its environment, which terminals and provider CLIs then inherit."""

    type: Literal["hello"] = "hello"
    role: Literal["window", "client"]
    environment: dict[str, str] | None = Field(default=None, repr=False)


class Stop(Message):
    """Asks a backend from another build to shut down, which it may refuse with `kept`."""

    type: Literal["stop"] = "stop"


class Quit(Message):
    """Asks the backend to close its windows and stop; unfinished work refuses it unless forced."""

    type: Literal["quit"] = "quit"
    force: bool = False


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


class Welcome(Message):
    """The backend is listening. `token` is the window's or the client's, by the hello's role."""

    type: Literal["welcome"] = "welcome"
    port: int
    token: str = Field(repr=False)
    pid: int
    build: str
    other_windows: int
    window: str | None = None


class Kept(Message):
    """The answer to `stop` while another window, a request or unfinished work needs the backend."""

    type: Literal["kept"] = "kept"


class QuitRefused(Message):
    type: Literal["quit-refused"] = "quit-refused"
    reason: str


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


ToBackend = Hello | Stop | Quit | Response | Failure | Cancelled
FromBackend = Welcome | StartFailed | Kept | QuitRefused | Request | Cancel

TO_BACKEND: TypeAdapter[ToBackend] = TypeAdapter(
    Annotated[ToBackend, Field(discriminator="type")]
)
FROM_BACKEND: TypeAdapter[FromBackend] = TypeAdapter(
    Annotated[FromBackend, Field(discriminator="type")]
)
