from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from pydantic import JsonValue, ValidationError

from verstehen.sidechat.inputs import clip
from verstehen.store.entries import Entry, MarkerEntry, image_count_note
from verstehen.store.model_identity import ModelIdentity
from verstehen.store.rewinds import RemovedContent, unused_id
from verstehen.store.side_chats import SideExchange, SideThread
from verstehen.teaching.compaction import (
    context_budget,
    effective_limit,
    projected_context_tokens,
    text_chars,
)

SIDE_CONTEXT_BUDGET_ERROR = "New side-chat exchanges exceed the selected model's context budget. The tutor paused before sending this request. Completed work and all pending side exchanges have been kept. Retry to let normal compaction free older lesson history, or select a model with a larger context window."
INTERRUPTED_REPLY = "Reply interrupted before completion"

ReplyState = Literal["pending", "stopped", "failed", "complete"]
Ledger = dict[str, dict[str, SideExchange]]


def reply_state(exchange: SideExchange) -> ReplyState:
    if exchange.pending:
        return "pending"
    if exchange.stopped:
        return "stopped"
    return "failed" if exchange.error is not None else "complete"


def side_delivery_ledger(entries: Sequence[Entry]) -> tuple[Ledger, dict[str, int]]:
    """Rebuild what was already delivered, per thread, from the saved side-question markers."""
    delivered: Ledger = {}
    revisions: dict[str, int] = {}
    for entry in entries:
        if entry.kind != "marker" or entry.marker_type != "side-question":
            continue
        details = entry.details
        if not isinstance(details, dict) or not isinstance(
            thread_id := details.get("thread_id"), str
        ):
            continue
        if not isinstance(updates := details.get("updates"), list):
            continue
        thread = delivered.setdefault(thread_id, {})
        for update in updates:
            if not isinstance(update, dict):
                continue
            try:
                exchange = SideExchange.model_validate(update)
            except ValidationError:
                continue
            if update.get("append") is True and (earlier := thread.get(exchange.id)):
                exchange.text = earlier.text + exchange.text
            thread[exchange.id] = exchange
        revisions[thread_id] = revisions.get(thread_id, 0) + 1
    return delivered, revisions


def interrupted(old: SideExchange) -> SideExchange:
    return old.model_copy(
        update={
            "pending": False,
            "error": INTERRUPTED_REPLY,
            "created_at": datetime.now(UTC),
        }
    )


def update_status(message: SideExchange, previous: SideExchange | None) -> str:
    if message.pending:
        return "\n[This helper reply is still generating; later text will arrive in a subsequent update.]"
    if message.stopped:
        return "\n[The learner stopped this helper reply; it is incomplete.]"
    if message.error is not None:
        return "\n[This helper reply failed or was interrupted; any recorded text is incomplete.]"
    if previous is not None and previous.pending:
        return "\n[This helper reply is now complete.]"
    return ""


def update_kind(
    message: SideExchange, previous: SideExchange | None, extends: bool
) -> str:
    if previous is None:
        return ""
    if previous.text == message.text:
        return " (reply status update)"
    return (
        " (continued reply)" if extends else " (updated wording of the earlier reply)"
    )


def is_live_exchange(message: SideExchange) -> bool:
    return message.model == "codex-live" or (
        message.request_id or message.id
    ).startswith("live_")


LIVE_CHAR_BUDGET = 8000
MIN_LIVE_CHAR_BUDGET = 600
Change = tuple[SideExchange, SideExchange | None]


def delivery_utterance(change: Change) -> tuple[str, dict[str, JsonValue]]:
    message, previous = change
    extends = previous is not None and message.text.startswith(previous.text)
    text = (
        message.text[len(previous.text) :]
        if previous is not None and extends
        else message.text
    )
    quoted = ""
    if previous is None and message.quotes:
        quoted = (
            "\n\n".join(f"Quoted tutor passage:\n{quote}" for quote in message.quotes)
            + "\n\n"
        )
    attached = image_count_note(len(message.images)) if previous is None else ""
    body = "\n".join(filter(None, [text, attached]))
    label = (
        "Side Chat activity"
        if message.model == "side-activity"
        else "Consultation requested through Live"
        if message.role == "user" and message.id.startswith("live_")
        else "Learner"
        if message.role == "user"
        else "Helper"
    )
    kind = update_kind(message, previous, extends)
    status = update_status(message, previous)
    update = message.model_dump(mode="json") | {"text": text, "append": extends}
    return f"{quoted}{label}{kind}:\n{body}{status}", update


def bounded_live_utterances(utterances: Sequence[str], limit: int) -> str | None:
    full = "\n\n".join(utterances)
    if text_chars(full) <= limit:
        return full
    if len(utterances) == 1:
        note = "\n[Middle omitted. The full transcript is in Side Chat.]\n"
        available = limit - text_chars(note)
        if available < 2:
            return None
        front = available * 2 // 3
        tail = (
            utterances[0]
            .encode("utf-16-le", errors="surrogatepass")[-(available - front) * 2 :]
            .decode("utf-16-le", errors="ignore")
        )
        return clip(utterances[0], front, ellipsis=False) + note + tail

    front, back = 1, len(utterances) - 1
    omitted = f"\n\n[{back - front} middle Live utterances omitted. The full transcript is in Side Chat.]\n\n"
    if front == back:
        omitted = "\n\n[Live text shortened. The full transcript is in Side Chat.]\n\n"
    available = limit - text_chars(omitted)
    if available < 2:
        return None
    first, last = utterances[0], utterances[-1]
    if text_chars(first) + text_chars(last) > available:
        first_limit = min(
            text_chars(first), max(available // 2, available - text_chars(last))
        )
        return (
            clip(first, first_limit, ellipsis=False)
            + omitted
            + clip(last, available - first_limit, ellipsis=False)
        )

    remaining = available - text_chars(first) - text_chars(last)
    while back - front > 1:
        left_cost = text_chars(utterances[front]) + 2
        right_cost = text_chars(utterances[back - 1]) + 2
        if min(left_cost, right_cost) > remaining:
            break
        if left_cost <= right_cost:
            front += 1
            remaining -= left_cost
        else:
            back -= 1
            remaining -= right_cost
    omitted = f"\n\n[{back - front} middle Live utterances omitted. The full transcript is in Side Chat.]\n\n"
    return "\n\n".join(utterances[:front]) + omitted + "\n\n".join(utterances[back:])


def side_conversation_entries(
    entries: Sequence[Entry],
    threads: Sequence[SideThread],
    removed: RemovedContent | None = None,
    *,
    live_char_budget: int = LIVE_CHAR_BUDGET,
) -> list[MarkerEntry]:
    """Record each new exchange or status change, grouping consecutive Live utterances."""
    removed = removed or RemovedContent()
    delivered, revisions = side_delivery_ledger(entries)
    present = {entry.entry_id for entry in entries}
    groups: list[tuple[str, list[Change]]] = []
    for thread in threads:
        if not thread.share_with_tutor:
            continue
        previous = delivered.get(thread.id, {})
        current = {message.id for message in thread.messages}
        changes = [(message, previous.get(message.id)) for message in thread.messages]
        changes.extend(
            (interrupted(old), old)
            for old in previous.values()
            if old.pending
            and old.id not in current
            and f"{thread.id}:{old.id}" not in removed.side_exchanges
        )
        live_group: list[Change] = []
        for message, old in changes:
            live = is_live_exchange(message)
            if not live:
                live_group = []
            if (
                old is not None
                and old.text == message.text
                and reply_state(old) == reply_state(message)
            ):
                continue
            if live and live_group:
                live_group.append((message, old))
            else:
                group = [(message, old)]
                groups.append((thread.id, group))
                if live:
                    live_group = group
    groups.sort(key=lambda group: group[1][0][0].created_at)
    markers = []
    for thread_id, group in groups:
        first = group[0][0]
        is_live = is_live_exchange(first)
        prefix = f"Recorded learner–helper conversation update\nConversation: {thread_id}\n\n"
        suffix = "\n\nEnd of recorded learner–helper conversation update."
        envelope = text_chars(prefix) + text_chars(suffix)
        if is_live and live_char_budget <= envelope:
            continue
        utterances, updates = zip(
            *(delivery_utterance(change) for change in group), strict=True
        )
        body = (
            bounded_live_utterances(utterances, live_char_budget - envelope)
            if is_live
            else utterances[0]
        )
        if body is None:
            continue
        content = prefix + body + suffix
        if is_live:
            live_char_budget -= text_chars(content)
        revision = revisions.get(thread_id, 0) + 1
        while (
            entry_id := f"exchange_{thread_id}_update_{revision}"
        ) in present or unused_id(entry_id, removed) != entry_id:
            revision += 1
        present.add(entry_id)
        revisions[thread_id] = revision
        markers.append(
            MarkerEntry(
                entry_id=entry_id,
                marker_type="side-question",
                content=content,
                details={"thread_id": thread_id, "updates": list(updates)},
                display=False,
                created_at=first.created_at,
            )
        )
    return markers


def side_context_capacity(
    entries: Sequence[Entry],
    system_prompt: str,
    context_limit: int | None,
    compaction_limit: int | None,
    model: ModelIdentity | None = None,
) -> int:
    budget = (
        effective_limit(compaction_limit, None)
        if context_limit is None
        else context_budget(context_limit)
    )
    return budget - projected_context_tokens(entries, system_prompt, model)


def side_context_fits(
    entries: Sequence[Entry],
    system_prompt: str,
    context_limit: int | None,
    compaction_limit: int | None,
    model: ModelIdentity | None = None,
) -> bool:
    """Whether the whole request fits: the model's limit minus the reserve, else the compaction threshold."""
    return (
        side_context_capacity(
            entries, system_prompt, context_limit, compaction_limit, model
        )
        >= 0
    )
