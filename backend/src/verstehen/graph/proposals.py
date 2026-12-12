from collections.abc import Sequence
from hashlib import sha256

from pydantic import BaseModel, Field, JsonValue

from verstehen.graph.writing import (
    AddChain,
    AddIdea,
    DeleteChain,
    DeleteIdea,
    EditIdea,
    GraphChange,
    MergeIdeas,
    apply_change,
    changed_nodes,
    draft_ledger,
    removed_nodes,
)
from verstehen.store.graph import GraphLedger


class GraphPreview(BaseModel):
    title: str
    before: list[str] = Field(default_factory=list)
    after: list[str] = Field(default_factory=list)
    warning: str | None = None
    dropped_chains: list[str] = Field(default_factory=list)
    match: str | None = None


class GraphProposalItem(BaseModel):
    id: str
    change: GraphChange
    snapshot: dict[str, JsonValue]
    preview: GraphPreview
    dependencies: list[str] = Field(default_factory=list)
    match_id: str | None = None


class GraphProposal(BaseModel):
    summary: str
    items: list[GraphProposalItem]


def describe_node(ledger: GraphLedger, node_id: str) -> str:
    node = next(n for n in ledger.nodes if n.id == node_id)
    return f"{node.name}: {node.statement}"


def describe_chain(ledger: GraphLedger, chain_id: str) -> str:
    chain = next(c for c in ledger.chains if c.id == chain_id)
    return (
        " + ".join(describe_node(ledger, n) for n in chain.premises)
        + " → "
        + describe_node(ledger, chain.conclusion)
    )


def snapshot(
    ledger: GraphLedger, change: GraphChange, match_id: str | None = None
) -> dict[str, JsonValue]:
    ids = changed_nodes(change)
    if isinstance(change, AddIdea) and match_id:
        ids.add(match_id)
    if isinstance(change, AddChain):
        live = {node.id for node in ledger.nodes}
        ids.update(n for n in [*change.premises, change.conclusion] if n in live)
    nodes: list[JsonValue] = [
        n.model_dump(mode="json") for n in ledger.nodes if n.id in ids
    ]
    chains: list[JsonValue] = []
    if isinstance(change, DeleteChain):
        chains = [
            c.model_dump(mode="json") for c in ledger.chains if c.id == change.chain_id
        ]
    elif isinstance(change, (DeleteIdea, MergeIdeas)):
        chains = [
            c.model_dump(mode="json")
            for c in ledger.chains
            if ids.intersection([*c.premises, c.conclusion])
        ]
    state: dict[str, JsonValue] = {"nodes": nodes, "chains": chains}
    if isinstance(change, AddChain):
        digest = sha256()
        for chain in ledger.chains:
            digest.update(chain.model_dump_json().encode())
        state["reasoning_sha256"] = digest.hexdigest()
    return state


def validate_changes(ledger: GraphLedger, changes: Sequence[GraphChange]) -> None:
    live = {n.id for n in ledger.nodes}
    chain_ids = {c.id for c in ledger.chains}
    local = [c.id for c in changes if isinstance(c, AddIdea)]
    errors: list[str] = []
    touched: set[str] = set()
    chain_targets: set[str] = set()
    removed = set().union(*(removed_nodes(c) for c in changes))
    for number, change in enumerate(changes, 1):
        reasons: list[str] = []
        ids = changed_nodes(change)
        if ids - live:
            reasons.append("Some ideas no longer exist. Read the nodes again.")
        if ids & touched:
            reasons.append("Two edit/delete/merge items touch the same idea.")
        touched.update(ids)
        match change:
            case AddIdea():
                if (
                    not change.id.startswith("p")
                    or not change.id[1:].isdigit()
                    or local.count(change.id) != 1
                ):
                    reasons.append('Give a unique local id such as "p1".')
                if not change.name.strip() or not change.statement.strip():
                    reasons.append("Name and statement must be non-empty.")
            case AddChain():
                endpoints = {*change.premises, change.conclusion}
                if endpoints - (live | set(local)):
                    reasons.append("Unknown chain endpoints.")
                if endpoints & removed:
                    reasons.append(
                        "A chain uses an idea deleted or merged away by this card."
                    )
                if not change.premises or change.conclusion in change.premises:
                    reasons.append(
                        "A chain needs premises distinct from its conclusion."
                    )
            case EditIdea():
                fields = [v for v in (change.name, change.statement) if v is not None]
                if not fields or any(not v.strip() for v in fields):
                    reasons.append("Give a non-empty name and/or statement.")
                if change.node_id in live:
                    node = next(n for n in ledger.nodes if n.id == change.node_id)
                    if (change.name is None or change.name == node.name) and (
                        change.statement is None or change.statement == node.statement
                    ):
                        reasons.append("This edit changes nothing.")
            case DeleteChain():
                if change.chain_id not in chain_ids:
                    reasons.append("This chain no longer exists.")
                if change.chain_id in chain_targets:
                    reasons.append("Two items delete the same chain.")
                chain_targets.add(change.chain_id)
            case MergeIdeas():
                if (
                    not change.merge_ids
                    or change.keep_id in change.merge_ids
                    or len(set(change.merge_ids)) != len(change.merge_ids)
                ):
                    reasons.append("Merge distinct ideas into one kept idea.")
        errors.extend(f"Item {number} ({change.kind}): {reason}" for reason in reasons)
    if errors:
        raise ValueError(
            "Nothing was proposed. Fix these items and call again:\n"
            + "\n".join(errors)
        )


def build_graph_proposal(
    ledger: GraphLedger,
    changes: Sequence[GraphChange],
    summary: str,
    matches: dict[str, str],
) -> GraphProposal:
    """Preview changes that already passed validate_changes against this ledger."""
    items: list[GraphProposalItem] = []
    errors: list[str] = []
    announced: set[str] = set()
    local_items = {
        c.id: f"item-{i}" for i, c in enumerate(changes, 1) if isinstance(c, AddIdea)
    }
    removed = set().union(*(removed_nodes(c) for c in changes))
    # Resolve local references in a private preview, regardless of item order.
    preview_ledger = draft_ledger(ledger)
    live = {n.id for n in ledger.nodes}
    mapping: dict[str, str] = {}
    for change in changes:
        if isinstance(change, AddIdea):
            target = matches.get(change.id)
            if target and target not in live:
                errors.append(f"{change.id}: auditor matched an unknown idea.")
            elif target in removed:
                errors.append(
                    f"{change.id}: its duplicate is deleted or merged away on this card."
                )
            else:
                apply_change(preview_ledger, change, "preview", mapping, target)
    for number, change in enumerate(changes, 1):
        match_id = matches.get(change.id) if isinstance(change, AddIdea) else None
        preview = GraphPreview(
            title=change.kind.replace("_", " ").capitalize()
            + (f" · {change.name}" if isinstance(change, AddIdea) else "")
        )
        dependencies: list[str] = []
        try:
            match change:
                case AddIdea():
                    preview.after = [
                        f"{change.name}: {change.statement}",
                        *change.aliases,
                    ]
                    if match_id:
                        preview.match = f"Already in your graph as {describe_node(ledger, match_id)}: adds this wording to it."
                case AddChain():
                    dependencies = list(
                        dict.fromkeys(
                            local_items[n]
                            for n in [*change.premises, change.conclusion]
                            if n in local_items
                        )
                    )
                    before_ids = {c.id for c in preview_ledger.chains}
                    apply_change(preview_ledger, change, "preview", mapping)
                    added = next(
                        c for c in preview_ledger.chains if c.id not in before_ids
                    )
                    preview.after = [describe_chain(preview_ledger, added.id)]
                case EditIdea():
                    preview.before = [describe_node(ledger, change.node_id)]
                    copy = draft_ledger(ledger)
                    apply_change(copy, change, "preview", {})
                    preview.after = [describe_node(copy, change.node_id)]
                case DeleteIdea() | DeleteChain() | MergeIdeas():
                    copy = draft_ledger(ledger)
                    preview.before = [
                        describe_node(ledger, n) for n in changed_nodes(change)
                    ]
                    if isinstance(change, DeleteChain):
                        preview.before = [describe_chain(ledger, change.chain_id)]
                    apply_change(copy, change, "preview", {})
                    surviving = {c.id for c in copy.chains}
                    announced.update({c.id for c in ledger.chains} - surviving)
                    preview.dropped_chains = list(
                        dict.fromkeys(
                            describe_chain(ledger, c.id)
                            for c in ledger.chains
                            if c.id not in surviving
                        )
                    )
                    if isinstance(change, MergeIdeas):
                        preview.after = [describe_node(copy, change.keep_id)]
                    preview.warning = "This cannot be undone."
        except (ValueError, StopIteration, KeyError) as error:
            errors.append(f"Item {number} ({change.kind}): {error}")
        items.append(
            GraphProposalItem(
                id=f"item-{number}",
                change=change,
                snapshot=snapshot(ledger, change, match_id),
                preview=preview,
                dependencies=dependencies,
                match_id=match_id,
            )
        )
    if not errors:
        combined = draft_ledger(ledger)
        resolved: dict[str, str] = {}
        for item in sorted(items, key=lambda i: isinstance(i.change, AddChain)):
            try:
                apply_change(combined, item.change, "preview", resolved, item.match_id)
            except (ValueError, StopIteration, KeyError) as error:
                errors.append(
                    f"{item.id}: these changes conflict when combined: {error}"
                )
        kept = {c.id for c in combined.chains}
        if {c.id for c in ledger.chains} - kept - announced:
            errors.append(
                "Together these changes remove a chain that no single item removes. "
                "Propose the merges on separate cards."
            )
    if errors:
        raise ValueError(
            "Nothing was proposed. Fix these items and call again:\n"
            + "\n".join(errors)
        )
    return GraphProposal(summary=summary, items=items)
