from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.lh_transfer.records import ChatRecord

Action = Literal["new", "extend", "up-to-date", "ahead", "copy", "unavailable"]


def derived_id(owner: str, original: str) -> str:
    return sha256(f"{owner}\0{original}".encode()).hexdigest()[:32]


def title_key(title: str) -> str:
    return " ".join(title.split()).casefold()


class OverwriteCandidate(BaseModel):
    id: str
    title: str
    messages: int


class SessionMatch(BaseModel):
    id: str
    title: str
    target_id: str
    target_title: str
    action: Action
    checked: bool = True
    reason: str | None = None
    overwrite_candidates: list[OverwriteCandidate] = Field(default_factory=list)


def relation(incoming: list[str], destination: list[str]) -> Action:
    common = min(len(incoming), len(destination))
    if incoming[:common] != destination[:common]:
        return "copy"
    if len(incoming) == len(destination):
        return "up-to-date"
    return "extend" if len(incoming) > len(destination) else "ahead"


def match_sessions(
    incoming: list[ChatRecord], destination: list[ChatRecord], origin: str
) -> list[SessionMatch]:
    by_id = {chat.id: chat for chat in destination}
    titles = {title_key(chat.title) for chat in destination}
    result = []
    for chat in incoming:
        ids = [m.id for m in chat.messages]
        current = by_id.get(chat.id)
        same_title = [
            other
            for other in destination
            if title_key(other.title) == title_key(chat.title)
        ]
        action: Action = (
            relation(ids, [m.id for m in current.messages])
            if current
            else ("copy" if same_title else "new")
        )
        target_id = chat.id
        target_title = current.title if current else chat.title
        if action in ("copy", "new"):
            # Search all stable fork points before deriving a new copy.
            for point in [*ids, "empty"]:
                copy_id = derived_id(chat.id, point)
                other = by_id.get(copy_id)
                if other is None:
                    continue
                copied = [derived_id(copy_id, mid) for mid in ids]
                candidate = relation(copied, [m.id for m in other.messages])
                if candidate != "copy":
                    current, target_id, target_title, action = (
                        other,
                        copy_id,
                        other.title,
                        candidate,
                    )
                    break
            if action == "copy":
                old = [m.id for m in current.messages] if current else []
                for point in ids:
                    copy_id = derived_id(chat.id, point)
                    other = by_id.get(copy_id)
                    if other is None:
                        continue
                    copied = [derived_id(copy_id, mid) for mid in ids]
                    common = next(
                        (
                            i
                            for i, (a, b) in enumerate(
                                zip(copied, [m.id for m in other.messages])
                            )
                            if a != b
                        ),
                        min(len(copied), len(other.messages)),
                    )
                    if common > 0:
                        old = ids[:common]
                index = next(
                    (i for i, mid in enumerate(ids) if i >= len(old) or old[i] != mid),
                    0,
                )
                target_id = derived_id(chat.id, ids[index] if ids else "empty")
                suffix = f"{chat.title.strip()} (from {origin})"
                target_title = suffix
                number = 2
                while title_key(target_title) in titles:
                    target_title = f"{suffix} {number}"
                    number += 1
        if action == "new" and title_key(target_title) in titles:
            suffix = f"{chat.title.strip()} (from {origin})"
            target_title = suffix
            number = 2
            while title_key(target_title) in titles:
                target_title = f"{suffix} {number}"
                number += 1
        candidates = {
            c.id: c for c in ([by_id[chat.id]] if chat.id in by_id else []) + same_title
        }
        if current is not None and action in ("copy", "ahead"):
            candidates.setdefault(current.id, current)
        result.append(
            SessionMatch(
                id=chat.id,
                title=chat.title,
                target_id=target_id,
                target_title=target_title,
                action=action,
                checked=action != "ahead",
                overwrite_candidates=[
                    OverwriteCandidate(id=c.id, title=c.title, messages=len(c.messages))
                    for c in candidates.values()
                ]
                if action in ("copy", "ahead")
                else [],
            )
        )
        titles.add(title_key(target_title))
    return result
