from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.lh_transfer.records import ChatRecord

Action = Literal["new", "extend", "up-to-date", "ahead", "copy", "unavailable"]
RetiredIds = frozenset[tuple[str, str]]
JobOwners = dict[str, set[str]]
JOB_ID_TAKEN = "Another session in the destination already uses one of its job ids."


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
    jobs: tuple[tuple[str, str], ...] = ()
    """Each job this side writes or holds, as (job id, tool call id)."""

    def ids(self) -> frozenset[str]:
        return self.all_ids.union(self.message_ids, (id for id, _ in self.jobs))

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
    shares: bool = False
    """Identical to a destination another source claims: brings only notebooks and a chosen note."""

    @property
    def writes(self) -> bool:
        """Whether this row writes the destination's chat and jobs."""
        return self.row.action != "ahead" and not self.shares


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
    target_ids = destination.ids()
    source_ids = source.ids()
    for id in source_ids:
        if id in target_ids:
            continue
        candidate = derived_id(destination.id, id)
        if candidate in target_ids:
            mapping[id] = candidate
    for id in target_ids:
        candidate = derived_id(source.id, id)
        if candidate in source_ids:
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


def retired_target(
    source: SessionHistory, destination: SessionHistory, retired: RetiredIds
) -> bool:
    mapping = lineage_map(source, destination)
    return any(owned.mapped(mapping) in retired for owned in source.owned_ids)


def takes_job(
    source: SessionHistory,
    mapping: dict[str, str],
    target: str,
    destination: SessionHistory | None,
    owners: JobOwners,
) -> bool:
    """Whether a job `source` brings has an id that another destination session uses."""
    linked = {call for _, call in destination.jobs} if destination else set()
    return any(
        mapping.get(call, call) not in linked
        and target not in owners.get(mapping.get(id, id), {target})
        for id, call in source.jobs
    )


def adds_to(source: SessionHistory, destination: SessionHistory) -> bool:
    """Whether `source` has side chat messages or jobs that `destination` lacks."""
    mapping = lineage_map(source, destination)
    known = {owned.mapped({}) for owned in destination.owned_ids}
    ids = {id for id, _ in destination.jobs}
    calls = {call for _, call in destination.jobs}
    return any(
        owned.entity in ("side_thread", "side_exchange")
        and owned.mapped(mapping) not in known
        for owned in source.owned_ids
    ) or any(
        mapping.get(id, id) not in ids and mapping.get(call, call) not in calls
        for id, call in source.jobs
    )


def preferences(
    source: SessionHistory, destinations: list[SessionHistory], retired: RetiredIds
) -> list[SessionHistory]:
    """The destinations that `source` continues or already matches, best first."""
    candidates = sorted(
        (
            other
            for other in destinations
            if related(source, other) and history_relation(source, other) != "copy"
        ),
        key=lambda other: (
            common_prefix(source, other),
            history_relation(source, other) == "up-to-date",
            source.id == other.id,
        ),
        reverse=True,
    )
    if not candidates or retired_target(source, candidates[0], retired):
        return []
    return [o for o in candidates if not retired_target(source, o, retired)]


def claim(
    claimants: list[int], destination: SessionHistory, sources: list[SessionHistory]
) -> list[int]:
    """The claimants a destination accepts: its writer first, then identical sharers."""
    writer = max(
        claimants,
        key=lambda index: (
            sources[index].id == destination.id,
            history_relation(sources[index], destination) == "up-to-date",
            common_prefix(sources[index], destination),
            -index,
        ),
    )
    if history_relation(sources[writer], destination) == "extend":
        return [writer]
    return [writer] + [
        index
        for index in claimants
        if index != writer
        and history_relation(sources[index], destination) == "up-to-date"
        and not adds_to(sources[index], destination)
    ]


@dataclass(frozen=True)
class Match:
    destination: SessionHistory
    shares: bool = False


def assign(
    sources: list[SessionHistory], choices: list[list[SessionHistory]]
) -> tuple[dict[int, Match], set[str]]:
    """Give each destination one writing source; listing order only breaks ties."""
    matches: dict[int, Match] = {}
    claims: dict[str, list[int]] = {}
    tried = [0] * len(sources)
    pending = list(range(len(sources)))
    while pending:
        index = pending.pop()
        if tried[index] == len(choices[index]):
            continue
        destination = choices[index][tried[index]]
        if history_relation(sources[index], destination) == "ahead":
            matches[index] = Match(destination)
            continue
        claimants = [*claims.get(destination.id, []), index]
        accepted = claims[destination.id] = claim(claimants, destination, sources)
        for rejected in set(claimants) - set(accepted):
            tried[rejected] += 1
            matches.pop(rejected, None)
            pending.append(rejected)
        for position, holder in enumerate(accepted):
            matches[holder] = Match(destination, shares=position > 0)
    return matches, set(claims)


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


@dataclass
class Occupancy:
    """What the destination holds, and the ids a new write must stay clear of."""

    histories: dict[str, SessionHistory]
    retired: RetiredIds
    reserved: dict[str, str]
    """Chat files that can't be read, by id, with the reason."""
    job_owners: JobOwners
    claimed: set[str]
    source_ids: set[str]


def unavailable_plan(source: SessionHistory, reason: str) -> SessionPlan:
    row = SessionMatch(
        id=source.id,
        title=source.title,
        target_id=source.id,
        target_title=source.title,
        action="unavailable",
        checked=False,
        reason=reason,
    )
    return SessionPlan(row, source)


def reserved_copy(source: SessionHistory, reserved: dict[str, str]) -> str | None:
    """Why an earlier copy of `source` can't be read, if one can't."""
    copies = (derived_id(source.id, point) for point in (*source.message_ids, "empty"))
    return next((reserved[id] for id in copies if id in reserved), None)


def copy_plan(
    source: SessionHistory,
    held: Occupancy,
    origin: str,
    titles: set[str],
    reason: str | None,
    point: str,
) -> SessionPlan:
    target = derived_id(source.id, point)
    while True:
        if target in held.reserved:
            return unavailable_plan(source, held.reserved[target])
        mapping = {id: derived_id(target, id) for id in source.ids()}
        mapping[source.id] = target
        existing = held.histories.get(target)
        blocked = ("session", target) in held.retired or any(
            owned.mapped(mapping) in held.retired for owned in source.owned_ids
        )
        if not blocked and existing is None:
            if target not in held.claimed | held.source_ids and not takes_job(
                source, mapping, target, None, held.job_owners
            ):
                row = SessionMatch(
                    id=source.id,
                    title=source.title,
                    target_id=target,
                    target_title=unique_title(source.title, origin, titles),
                    action="copy",
                    checked=reason is None,
                    reason=reason,
                    added_messages=len(source.message_ids),
                )
                return SessionPlan(row, source, id_map=mapping, new_copy=True)
        elif not blocked and existing is not None:
            action = history_relation(source, existing)
            if action != "copy" and not retired_target(source, existing, held.retired):
                mapping = lineage_map(source, existing)
                if action == "ahead" or (
                    target not in held.claimed
                    and not takes_job(
                        source, mapping, target, existing, held.job_owners
                    )
                ):
                    row = SessionMatch(
                        id=source.id,
                        title=source.title,
                        target_id=existing.id,
                        target_title=existing.title,
                        action=action,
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
    *,
    refused: dict[str, str] | None = None,
    reserved: dict[str, str] | None = None,
    job_owners: JobOwners | None = None,
) -> list[SessionPlan]:
    refused, reserved = refused or {}, reserved or {}
    choices = [
        []
        if source.id in refused or source.id in reserved
        else preferences(source, destination, retired)
        for source in incoming
    ]
    matches, claimed = assign(incoming, choices)
    held = Occupancy(
        {history.id: history for history in destination},
        retired,
        reserved,
        job_owners or {},
        claimed,
        {source.id for source in incoming},
    )
    titles = {title_key(history.title) for history in destination}
    result = []
    for index, source in enumerate(incoming):
        match = matches.get(index)
        relatives = [other for other in destination if related(source, other)]
        same_title = [
            other
            for other in destination
            if title_key(other.title) == title_key(source.title)
        ]
        reason = retired_reason(source, retired)
        blocked = refused.get(source.id) or reserved.get(source.id)
        mapping: dict[str, str] = {}
        if match is not None:
            mapping = lineage_map(source, match.destination)
            if history_relation(source, match.destination) != "ahead" and takes_job(
                source,
                mapping,
                match.destination.id,
                match.destination,
                held.job_owners,
            ):
                blocked = JOB_ID_TAKEN
        elif blocked is None:
            blocked = reserved_copy(source, reserved)
        if blocked is not None:
            plan = unavailable_plan(source, blocked)
        elif match is not None:
            best = match.destination
            action = history_relation(source, best)
            row = SessionMatch(
                id=source.id,
                title=source.title,
                target_id=best.id,
                target_title=best.title,
                action=action,
                checked=action != "ahead" and reason is None,
                reason=reason,
                added_messages=max(0, len(source.message_ids) - len(best.message_ids)),
            )
            plan = SessionPlan(row, source, best, mapping, shares=match.shares)
        elif (
            reason
            or relatives
            or same_title
            or takes_job(source, {}, source.id, None, held.job_owners)
        ):
            common = max(
                (common_prefix(source, other) for other in relatives), default=0
            )
            point = (
                source.message_ids[common]
                if common < len(source.message_ids)
                else "empty"
            )
            plan = copy_plan(source, held, origin, titles, reason, point)
            if plan.destination is not None and plan.writes:
                held.claimed.add(plan.destination.id)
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
