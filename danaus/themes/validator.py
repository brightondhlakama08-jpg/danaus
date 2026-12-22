# SPDX-License-Identifier: GPL-2.0-or-later
"""A small JSON Schema (draft 2020-12) validator for theme.schema.json.

QGIS's Python has no jsonschema package, so this covers only the keywords the
theme schema uses: type, enum, const, required, properties, patternProperties,
additionalProperties, propertyNames, items, minItems, maxItems, minLength,
maxLength, pattern, minimum, maximum and local $ref. Any other keyword raises
an error rather than being ignored, so a schema change can't silently pass.
The tests compare its results with the real jsonschema package.
"""

from __future__ import annotations

import re

SUPPORTED = {
    "$schema", "$id", "$defs", "$ref", "title", "description", "type", "enum", "const",
    "required", "properties", "patternProperties", "additionalProperties", "propertyNames",
    "items", "minItems", "maxItems", "minLength", "maxLength", "pattern", "minimum", "maximum",
}

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool)
    or isinstance(v, float) and v.is_integer(),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


class SchemaError(ValueError):
    """The schema uses a keyword this validator doesn't support."""


def _path(parts) -> str:
    return "/".join(str(p) for p in parts) or "(top level)"


def _equal(a, b) -> bool:
    # JSON equality: true is not 1.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


class Validator:
    def __init__(self, schema: dict):
        self.root = schema
        self._check_keywords(schema)

    def _check_keywords(self, node) -> None:
        if isinstance(node, dict):
            unknown = set(node) - SUPPORTED
            if unknown:
                raise SchemaError(f"Unsupported schema keyword: {sorted(unknown)[0]}")
            for key, value in node.items():
                if key in ("properties", "patternProperties", "$defs"):
                    for sub in value.values():
                        self._check_keywords(sub)
                elif key in ("items", "additionalProperties", "propertyNames") and isinstance(
                    value, dict
                ):
                    self._check_keywords(value)

    def _resolve(self, ref: str) -> dict:
        if not ref.startswith("#/"):
            raise SchemaError(f"Only local $ref is supported: {ref}")
        node = self.root
        for part in ref[2:].split("/"):
            node = node[part]
        return node

    def errors(self, instance) -> list:
        """Every problem as 'path: message'. An empty list means valid."""
        out = []
        self._validate(instance, self.root, [], out)
        return out

    def _validate(self, value, schema, path, out) -> None:  # noqa: C901 (one keyword per branch)
        if schema is True or schema == {}:
            return
        if schema is False:
            out.append(f"{_path(path)}: not allowed")
            return
        if "$ref" in schema:
            self._validate(value, self._resolve(schema["$ref"]), path, out)
        if "type" in schema:
            types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
            if not any(_TYPES[t](value) for t in types):
                out.append(f"{_path(path)}: should be {' or '.join(types)}")
                return
        if "const" in schema and not _equal(value, schema["const"]):
            out.append(f"{_path(path)}: should be {schema['const']!r}")
        if "enum" in schema and not any(_equal(value, e) for e in schema["enum"]):
            out.append(f"{_path(path)}: should be one of {', '.join(map(str, schema['enum']))}")
        if isinstance(value, str):
            if "minLength" in schema and len(value) < schema["minLength"]:
                out.append(f"{_path(path)}: shorter than {schema['minLength']} characters")
            if "maxLength" in schema and len(value) > schema["maxLength"]:
                out.append(f"{_path(path)}: longer than {schema['maxLength']} characters")
            if "pattern" in schema and not re.search(schema["pattern"], value):
                out.append(f"{_path(path)}: doesn't match {schema['pattern']}")
        if _TYPES["number"](value):
            if "minimum" in schema and value < schema["minimum"]:
                out.append(f"{_path(path)}: less than {schema['minimum']}")
            if "maximum" in schema and value > schema["maximum"]:
                out.append(f"{_path(path)}: more than {schema['maximum']}")
        if isinstance(value, list):
            if "minItems" in schema and len(value) < schema["minItems"]:
                out.append(f"{_path(path)}: fewer than {schema['minItems']} items")
            if "maxItems" in schema and len(value) > schema["maxItems"]:
                out.append(f"{_path(path)}: more than {schema['maxItems']} items")
            if "items" in schema:
                for i, item in enumerate(value):
                    self._validate(item, schema["items"], [*path, i], out)
        if isinstance(value, dict):
            self._object(value, schema, path, out)

    def _object(self, value, schema, path, out) -> None:
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{_path(path)}: missing {key}")
        props = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        for key, item in value.items():
            if "propertyNames" in schema:
                self._validate(key, schema["propertyNames"], [*path, key], out)
            matched = False
            if key in props:
                matched = True
                self._validate(item, props[key], [*path, key], out)
            for pattern, sub in patterns.items():
                if re.search(pattern, key):
                    matched = True
                    self._validate(item, sub, [*path, key], out)
            if not matched and "additionalProperties" in schema:
                extra = schema["additionalProperties"]
                if extra is False:
                    out.append(f"{_path(path)}: unexpected field {key}")
                elif isinstance(extra, dict):
                    self._validate(item, extra, [*path, key], out)
