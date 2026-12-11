from secrets import token_hex
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from verstehen.graph.deletion import delete_node_traces
from verstehen.graph.merge import (
    Proposition,
    chain_assertion,
    node_assertion,
    simplify_chains,
)
from verstehen.graph.model import chain_key
from verstehen.store.graph import GraphChain, GraphLedger, timestamp


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AddIdea(Change):
    kind: Literal["add_idea"]
    id: str
    name: str
    statement: str
    aliases: list[str] = Field(default_factory=list)


class AddChain(Change):
    kind: Literal["add_chain"]
    premises: list[str]
    conclusion: str


class EditIdea(Change):
    kind: Literal["edit_idea"]
    node_id: str
    name: str | None = None
    statement: str | None = None


class DeleteIdea(Change):
    kind: Literal["delete_idea"]
    node_id: str


class DeleteChain(Change):
    kind: Literal["delete_chain"]
    chain_id: str


class MergeIdeas(Change):
    kind: Literal["merge_ideas"]
    keep_id: str
    merge_ids: list[str]


GraphChange = Annotated[
    AddIdea | AddChain | EditIdea | DeleteIdea | DeleteChain | MergeIdeas,
    Field(discriminator="kind"),
]


def add_idea(
    ledger: GraphLedger, change: AddIdea, session_id: str, target: str | None = None
) -> str:
    node_id = target or "n_" + token_hex(6)
    ledger.nodes.append(
        node_assertion(
            Proposition(
                id=change.id,
                name=change.name,
                statement=change.statement,
                aliases=change.aliases,
            ),
            node_id,
            session_id,
            timestamp(),
        )
    )
    return node_id


def add_chain(
    ledger: GraphLedger, premises: list[str], conclusion: str, session_id: str
) -> str:
    line = chain_assertion(
        list(dict.fromkeys(premises)), conclusion, session_id, timestamp()
    )
    require_chain(ledger, line)
    ledger.chains.append(line)
    return line.id


def require_chain(ledger: GraphLedger, line: GraphChain) -> None:
    live = {n.id for n in ledger.nodes}
    if not line.premises or line.conclusion in line.premises:
        raise ValueError("A chain needs premises distinct from its conclusion.")
    if any(n not in live for n in [*line.premises, line.conclusion]):
        raise ValueError("A chain endpoint no longer exists.")
    if any(chain_key(c) == chain_key(line) for c in ledger.chains):
        raise ValueError("This chain is already in your graph.")
    before = {chain_key(c) for c in ledger.chains}
    after = {chain_key(c) for c in simplify_chains([*ledger.chains, line])}
    if chain_key(line) not in after or not before.issubset(after):
        raise ValueError(
            "This chain is redundant with existing reasoning; no chain was proposed."
        )


def edit_idea(ledger: GraphLedger, change: EditIdea) -> None:
    identity = next(n for n in ledger.nodes if n.id == change.node_id)
    old = identity.statement
    if change.name is not None:
        identity.name = change.name
    if change.statement is not None:
        identity.statement = change.statement
        for row in ledger.nodes:
            if row.id == change.node_id:
                row.aliases = [a for a in row.aliases if a != old]
                if row is not identity and row.statement == old:
                    row.statement = change.statement


def merge_ideas(ledger: GraphLedger, change: MergeIdeas) -> list[str]:
    away = set(change.merge_ids)
    moved = [
        n.model_copy(update={"id": change.keep_id}, deep=True)
        for n in ledger.nodes
        if n.id in away
    ]
    ledger.nodes = [n for n in ledger.nodes if n.id not in away] + moved
    out: list[GraphChain] = []
    keys: dict[str, GraphChain] = {}
    dropped: list[str] = []
    for row in ledger.chains:
        conclusion = change.keep_id if row.conclusion in away else row.conclusion
        premises = list(
            dict.fromkeys(change.keep_id if n in away else n for n in row.premises)
        )
        premises = [n for n in premises if n != conclusion]
        if not premises:
            dropped.append(row.id)
            continue
        line = row.model_copy(
            update={"premises": premises, "conclusion": conclusion}, deep=True
        )
        key = chain_key(line)
        if key in keys:
            survivor = keys[key]
            survivor.provenance.extend(
                p for p in line.provenance if p not in survivor.provenance
            )
            if row.id != survivor.id:
                dropped.append(row.id)
        else:
            keys[key] = line
            out.append(line)
    ledger.chains = out
    ledger.positions = {
        id: p
        for id, p in ledger.positions.items()
        if id not in away and id not in dropped
    }
    return dropped


def changed_nodes(change: GraphChange) -> set[str]:
    match change:
        case EditIdea() | DeleteIdea():
            return {change.node_id}
        case MergeIdeas():
            return {change.keep_id, *change.merge_ids}
        case _:
            return set()


def removed_nodes(change: GraphChange) -> set[str]:
    match change:
        case DeleteIdea():
            return {change.node_id}
        case MergeIdeas():
            return set(change.merge_ids)
        case _:
            return set()


def apply_change(
    ledger: GraphLedger,
    change: GraphChange,
    session_id: str,
    mapping: dict[str, str],
    match: str | None = None,
) -> None:
    match change:
        case AddIdea():
            mapping[change.id] = add_idea(ledger, change, session_id, match)
        case AddChain():
            add_chain(
                ledger,
                [mapping.get(n, n) for n in change.premises],
                mapping.get(change.conclusion, change.conclusion),
                session_id,
            )
        case EditIdea():
            edit_idea(ledger, change)
        case DeleteIdea():
            delete_node_traces(ledger, change.node_id)
        case DeleteChain():
            delete_node_traces(ledger, change.chain_id)
        case MergeIdeas():
            merge_ideas(ledger, change)
