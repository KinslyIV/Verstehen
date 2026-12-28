from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.lh_transfer.records import ChatRecord

Action = Literal["new", "extend", "up-to-date", "ahead", "copy", "unavailable"]
RetiredIds = frozenset[tuple[str, str]]


def derived_id(owner: str, original: str) -> str:
    return sha256(f"{owner}\0{original}".encode()).hexdigest()[:32]


def title_key(title: str) -> str:
    return " ".join(title.split()).casefold()


@dataclass(frozen=True)
class OwnedId:
    entity: str
    parts: tuple[str, ...]

    def mapped(self, mapping: dict[str, str]) -> tuple[str, str]:
        return self.entity, ":".join(mapping.get(part, part) for part in self.parts)


@dataclass(frozen=True)
class SessionHistory:
    id: str
    title: str
    message_ids: tuple[str, ...]
    all_ids: frozenset[str] = frozenset()
    owned_ids: tuple[OwnedId, ...] = ()
    running: bool = False

    @classmethod
    def chat(cls, chat: ChatRecord) -> "SessionHistory":
        ids = tuple(message.id for message in chat.messages)
        return cls(chat.id, chat.title, ids, frozenset(ids))


class OverwriteCandidate(BaseModel):
    id: str
    title: str
    messages: int
    note_warning: str | None = None


class SessionMatch(BaseModel):
    id: str
    title: str
    target_id: str
    target_title: str
    action: Action
    checked: bool = True
    reason: str | None = None
    overwrite_candidates: list[OverwriteCandidate] = Field(default_factory=list)
    added_messages: int = 0
    label: str = "New"


@dataclass
class SessionPlan:
    row: SessionMatch
    source: SessionHistory
    destination: SessionHistory | None = None
    id_map: dict[str, str] = field(default_factory=dict)
    new_copy: bool = False


def equivalent(left: str, right: str, source: str, destination: str) -> bool:
    return left == right or any(
        derived_id(copy, left) == right or derived_id(copy, right) == left
        for copy in (source, destination)
    )


def related(source: SessionHistory, destination: SessionHistory) -> bool:
    if source.id == destination.id:
        return True
    if any(
        source.id == derived_id(destination.id, point)
        for point in (*destination.message_ids, "empty")
    ):
        return True
    if any(
        destination.id == derived_id(source.id, point)
        for point in (*source.message_ids, "empty")
    ):
        return True
    return any(
        a != b and equivalent(a, b, source.id, destination.id)
        for a, b in zip(source.message_ids, destination.message_ids)
    )


def common_prefix(source: SessionHistory, destination: SessionHistory) -> int:
    return next(
        (
            index
            for index, (left, right) in enumerate(
                zip(source.message_ids, destination.message_ids)
            )
            if not equivalent(left, right, source.id, destination.id)
        ),
        min(len(source.message_ids), len(destination.message_ids)),
    )


def relation(incoming: list[str], destination: list[str]) -> Action:
    common = min(len(incoming), len(destination))
    if incoming[:common] != destination[:common]:
        return "copy"
    if len(incoming) == len(destination):
        return "up-to-date"
    return "extend" if len(incoming) > len(destination) else "ahead"


def history_relation(source: SessionHistory, destination: SessionHistory) -> Action:
    if common_prefix(source, destination) < min(
        len(source.message_ids), len(destination.message_ids)
    ):
        return "copy"
    if len(source.message_ids) == len(destination.message_ids):
        return "up-to-date"
    return (
        "extend" if len(source.message_ids) > len(destination.message_ids) else "ahead"
    )


def lineage_map(source: SessionHistory, destination: SessionHistory) -> dict[str, str]:
    mapping = {source.id: destination.id}
    target_ids = destination.all_ids | frozenset(destination.message_ids)
    for id in source.all_ids | frozenset(source.message_ids):
        if id in target_ids:
            continue
        candidate = derived_id(destination.id, id)
        if candidate in target_ids:
            mapping[id] = candidate
    for id in target_ids:
        candidate = derived_id(source.id, id)
        if candidate in source.all_ids or candidate in source.message_ids:
            mapping[candidate] = id
    for left, right in zip(source.message_ids, destination.message_ids):
        if equivalent(left, right, source.id, destination.id):
            mapping[left] = right
    return mapping


def retired_reason(source: SessionHistory, retired: RetiredIds) -> str | None:
    if ("session", source.id) in retired:
        return "You deleted this session in Verstehen"
    if any(owned.mapped({}) in retired for owned in source.owned_ids):
        return "Includes messages you reverted in Verstehen"
    return None


def unique_title(title: str, origin: str, titles: set[str]) -> str:
    suffix = f"{title.strip()} (from {origin})"
    candidate = suffix
    number = 2
    while title_key(candidate) in titles:
        candidate = f"{suffix} {number}"
        number += 1
    return candidate


def label_for(row: SessionMatch, origin: str) -> str:
    labels = {
        "new": "New",
        "up-to-date": "Up to date",
        "copy": "Will be added as a copy",
        "unavailable": "Can't be transferred",
    }
    if row.action == "extend":
        return f"Adds {row.added_messages} messages"
    if row.action == "ahead":
        return f"{'Verstehen' if origin == 'LearnHarness' else 'LearnHarness'} has newer messages"
    return labels[row.action]


def copy_plan(
    source: SessionHistory,
    destinations: dict[str, SessionHistory],
    origin: str,
    titles: set[str],
    retired: RetiredIds,
    reason: str | None,
    point: str,
) -> SessionPlan:
    target = derived_id(source.id, point)
    while True:
        mapping = {
            id: derived_id(target, id)
            for id in source.all_ids | frozenset(source.message_ids)
        }
        mapping[source.id] = target
        existing = destinations.get(target)
        blocked = ("session", target) in retired or any(
            owned.mapped(mapping) in retired for owned in source.owned_ids
        )
        if not blocked and existing is None:
            title = unique_title(source.title, origin, titles)
            row = SessionMatch(
                id=source.id,
                title=source.title,
                target_id=target,
                target_title=title,
                action="copy",
                checked=reason is None,
                reason=reason,
                added_messages=len(source.message_ids),
            )
            return SessionPlan(row, source, id_map=mapping, new_copy=True)
        if (
            not blocked
            and existing is not None
            and history_relation(source, existing) != "copy"
        ):
            mapping = lineage_map(source, existing)
            if not any(owned.mapped(mapping) in retired for owned in source.owned_ids):
                row = SessionMatch(
                    id=source.id,
                    title=source.title,
                    target_id=existing.id,
                    target_title=existing.title,
                    action=history_relation(source, existing),
                    checked=reason is None,
                    reason=reason,
                    added_messages=max(
                        0, len(source.message_ids) - len(existing.message_ids)
                    ),
                )
                return SessionPlan(row, source, existing, mapping)
        target = derived_id(target, "next-copy")


def plan_sessions(
    incoming: list[SessionHistory],
    destination: list[SessionHistory],
    origin: str,
    retired: RetiredIds = frozenset(),
) -> list[SessionPlan]:
    by_id = {history.id: history for history in destination}
    titles = {title_key(history.title) for history in destination}
    result = []
    for source in incoming:
        relatives = [other for other in destination if related(source, other)]
        candidates = [
            other for other in relatives if history_relation(source, other) != "copy"
        ]
        best = max(
            candidates,
            key=lambda other: (
                common_prefix(source, other),
                history_relation(source, other) == "up-to-date",
                source.id == other.id,
            ),
            default=None,
        )
        reason = retired_reason(source, retired)
        mapping = lineage_map(source, best) if best is not None else {}
        unsafe = best is not None and any(
            owned.mapped(mapping) in retired for owned in source.owned_ids
        )
        same_title = [
            other
            for other in destination
            if title_key(other.title) == title_key(source.title)
        ]
        if best is not None and not unsafe:
            row = SessionMatch(
                id=source.id,
                title=source.title,
                target_id=best.id,
                target_title=best.title,
                action=history_relation(source, best),
                checked=history_relation(source, best) != "ahead" and reason is None,
                reason=reason,
                added_messages=max(0, len(source.message_ids) - len(best.message_ids)),
            )
            plan = SessionPlan(row, source, best, mapping)
        elif reason or relatives or same_title:
            common = max(
                (common_prefix(source, other) for other in relatives), default=0
            )
            point = (
                source.message_ids[common]
                if common < len(source.message_ids)
                else "empty"
            )
            plan = copy_plan(source, by_id, origin, titles, retired, reason, point)
        else:
            row = SessionMatch(
                id=source.id,
                title=source.title,
                target_id=source.id,
                target_title=source.title
                if title_key(source.title) not in titles
                else unique_title(source.title, origin, titles),
                action="new",
                added_messages=len(source.message_ids),
            )
            plan = SessionPlan(row, source)
        replacements = {other.id: other for other in [*same_title, *relatives]}
        if plan.row.action in ("copy", "ahead"):
            plan.row.overwrite_candidates = [
                OverwriteCandidate(
                    id=other.id, title=other.title, messages=len(other.message_ids)
                )
                for other in replacements.values()
                if not other.running
            ]
        plan.row.label = label_for(plan.row, origin)
        titles.add(title_key(plan.row.target_title))
        result.append(plan)
    return result


def match_sessions(
    incoming: list[ChatRecord], destination: list[ChatRecord], origin: str
) -> list[SessionMatch]:
    return [
        plan.row
        for plan in plan_sessions(
            [SessionHistory.chat(chat) for chat in incoming],
            [SessionHistory.chat(chat) for chat in destination],
            origin,
        )
    ]
