"""Pydantic models as strict JSON schemas for Groq's constrained decoding (spec p. 16 Table 6,
p. 66 §C.1): every property in `required`, optional values as unions with null,
`additionalProperties: false` on every object, `$defs` and `$ref` allowed."""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel

# keywords the strict exporter passes through; anything else fails loudly
ALLOWED = {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf", "$ref", "$defs", "description", "const"}


class StrictSchemaError(ValueError):
    pass


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = copy.deepcopy(model.model_json_schema())
    _clean(schema, path=model.__name__)
    return schema


def _clean(node: Any, path: str) -> None:
    if isinstance(node, list):
        for i, x in enumerate(node):
            _clean(x, f"{path}[{i}]")
        return
    if not isinstance(node, dict):
        return
    node.pop("title", None)
    for key in list(node):
        if key not in ALLOWED:
            raise StrictSchemaError(f"{path}: keyword '{key}' is not allowed in a strict schema")
    if node.get("type") == "object" or "properties" in node:
        props = node.get("properties", {})
        if node.get("additionalProperties") is not False:
            raise StrictSchemaError(f"{path}: objects need additionalProperties false (model_config extra='forbid')")
        missing = set(props) - set(node.get("required", []))
        if missing:
            raise StrictSchemaError(f"{path}: every property must be required; give no defaults ({', '.join(sorted(missing))})")
        for name, sub in props.items():
            _clean(sub, f"{path}.{name}")
    for key in ("items", "anyOf"):
        if key in node:
            _clean(node[key], f"{path}.{key}")
    for name, sub in node.get("$defs", {}).items():
        _clean(sub, f"{path}.$defs.{name}")
