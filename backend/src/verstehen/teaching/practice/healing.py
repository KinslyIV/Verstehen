from collections.abc import Mapping, Sequence
from typing import Protocol

from verstehen.teaching.questions.validation import parse_json, strip_model_value_debris


class GraphNodeTarget(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...


def _literals_of(prop: Mapping[str, object]) -> list[object]:
    literals: list[object] = []
    if isinstance(any_of := prop.get("anyOf"), list):
        for member in any_of:
            if isinstance(member, Mapping):
                literals.extend(_literals_of(member))
    if isinstance(enum_values := prop.get("enum"), list):
        literals.extend(enum_values)
    if "const" in prop:
        literals.append(prop["const"])
    return literals


def _accepts_type(prop: Mapping[str, object], expected: str) -> bool:
    if prop.get("type") == expected:
        return True
    if isinstance(any_of := prop.get("anyOf"), list):
        return any(
            isinstance(member, Mapping) and member.get("type") == expected
            for member in any_of
        )
    return False


def _healed_value(raw: str, prop: Mapping[str, object]) -> object:
    literals = _literals_of(prop)
    if raw in literals:
        return raw
    parsed = parse_json(raw)
    if parsed in literals:
        return parsed
    if parsed is None and _accepts_type(prop, "null"):
        return None
    if isinstance(parsed, bool):
        return parsed if _accepts_type(prop, "boolean") else raw
    if isinstance(parsed, (int, float)) and (
        _accepts_type(prop, "number") or _accepts_type(prop, "integer")
    ):
        return parsed
    if isinstance(parsed, list) and _accepts_type(prop, "array"):
        return parsed
    return raw


def heal_encoded_arguments(args: object, schema: Mapping[str, object]) -> object:
    """Heal JSON-encoded string arguments for literals, null, booleans, numbers, and arrays."""
    properties = schema.get("properties")
    if not isinstance(args, dict) or not isinstance(properties, Mapping):
        return args
    healed = dict(args)
    for key, prop in properties.items():
        if isinstance(prop, Mapping) and isinstance(raw := args.get(key), str):
            healed[key] = _healed_value(raw, prop)
    return healed if healed != args else args


def _id_and_name(node: GraphNodeTarget | Mapping[str, str]) -> tuple[str, str]:
    if isinstance(node, Mapping):
        return node["id"], node["name"]
    return node.id, node.name


def resolve_target_id(
    target: str, nodes: Sequence[GraphNodeTarget | Mapping[str, str]]
) -> str | None:
    """Resolve a target string to a canonical proposition id by exact id, then case-insensitive name."""
    cleaned = strip_model_value_debris(target)
    if not cleaned:
        return None
    if any(_id_and_name(node)[0] == cleaned for node in nodes):
        return cleaned
    lower = cleaned.lower()
    for node in nodes:
        node_id, name = _id_and_name(node)
        if strip_model_value_debris(name).lower() == lower:
            return node_id
    return None
