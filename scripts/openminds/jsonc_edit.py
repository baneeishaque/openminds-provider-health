"""Minimal JSONC reading and existing-provider block replacement."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from typing import Any


class JsoncError(ValueError):
    """Malformed JSONC or a refused semantic change."""


def strip_jsonc(text: str) -> str:
    """Remove comments and trailing commas outside strings."""
    output: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(text):
        char = text[index]
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            output.append(char)
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end == -1:
                raise JsoncError("unterminated block comment")
            index = end + 2
            continue
        output.append(char)
        index += 1
    cleaned = "".join(output)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def loads(text: str) -> Any:
    """Parse JSONC through the standard JSON parser."""
    try:
        return json.loads(strip_jsonc(text))
    except json.JSONDecodeError as error:
        raise JsoncError(str(error)) from error


def _match_brace(text: str, start: int) -> int:
    depth = 0
    in_string = False
    escaped = False
    index = start
    while index < len(text):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif text.startswith("//", index):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end
            continue
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end == -1:
                raise JsoncError("unterminated block comment")
            index = end + 2
            continue
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise JsoncError("unbalanced object braces")


def _object_span(text: str, key: str, start: int = 0, end: int | None = None) -> tuple[int, int, int]:
    limit = len(text) if end is None else end
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*:\s*')
    match = pattern.search(text, start, limit)
    if match is None:
        raise JsoncError(f"key not found: {key}")
    brace = text.find("{", match.end(), limit)
    if brace == -1:
        raise JsoncError(f"key is not an object: {key}")
    return match.start(), brace, _match_brace(text, brace)


def provider_value_span(text: str, provider_id: str) -> tuple[int, int]:
    """Return the existing provider value's brace span."""
    _, provider_start, provider_end = _object_span(text, "provider")
    _, value_start, value_end = _object_span(text, provider_id, provider_start, provider_end)
    return value_start, value_end


def _line_indent(text: str, position: int) -> int:
    line_start = text.rfind("\n", 0, position) + 1
    return position - line_start - len(text[line_start:position].lstrip(" "))


def _format_value(value: Any, indent: int) -> str:
    serialized = json.dumps(value, indent=2, ensure_ascii=False)
    lines = serialized.splitlines()
    return lines[0] + "".join("\n" + " " * indent + line for line in lines[1:])


@dataclass(frozen=True)
class ConfigChange:
    """One provider-block replacement."""

    provider_id: str
    before: str
    after: str

    @property
    def changed(self) -> bool:
        return self.before != self.after


def replace_provider(text: str, provider_id: str, provider: dict[str, Any]) -> ConfigChange:
    """Replace an existing provider block and verify only that member changed."""
    before = loads(text)
    value_start, value_end = provider_value_span(text, provider_id)
    indent = _line_indent(text, value_start)
    replacement = _format_value(provider, indent)
    after_text = text[:value_start] + replacement + text[value_end + 1 :]
    after = loads(after_text)
    expected = copy.deepcopy(before)
    expected["provider"][provider_id] = provider
    if after != expected:
        raise JsoncError("provider replacement changed unrelated configuration")
    return ConfigChange(provider_id, text, after_text)
