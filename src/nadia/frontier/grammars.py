"""GBNF grammar constraints, JSON Schemas & 1-shot micro-exemplars for 1B-4B models."""

from __future__ import annotations

from typing import Any, Literal

GrammarMode = Literal["tool_call", "json", "a2ui"]

JSON_OBJECT_GBNF = r"""
root   ::= object
object ::= "{" ws (pair ("," ws pair)*)? "}" ws
pair   ::= string ":" ws value
value  ::= object | array | string | number | ("true" | "false" | "null") ws
array  ::= "[" ws (value ("," ws value)*)? "]" ws
string ::= "\"" ([^"\\\x7F\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\"" ws
number ::= ("-"? ([0-9] | [1-9] [0-9]*)) ("." [0-9]+)? ([eE] [-+]? [0-9]+)? ws
ws     ::= ([ \t\n\r]*)
""".strip()

TOOL_CALL_GBNF = r"""
root   ::= "<tool_call>\n" call_obj "\n</tool_call>"
call_obj ::= "{" ws "\"name\":" ws string "," ws "\"arguments\":" ws object "}" ws
object ::= "{" ws (pair ("," ws pair)*)? "}" ws
pair   ::= string ":" ws value
value  ::= object | array | string | number | ("true" | "false" | "null") ws
array  ::= "[" ws (value ("," ws value)*)? "]" ws
string ::= "\"" ([^"\\\x7F\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\"" ws
number ::= ("-"? ([0-9] | [1-9] [0-9]*)) ("." [0-9]+)? ws
ws     ::= ([ \t\n\r]*)
""".strip()

A2UI_SURFACE_GBNF = r"""
root   ::= "{" ws "\"version\":" ws "\"a2ui/v1\"" "," ws "\"id\":" ws string "," ws
           "\"title\":" ws string "," ws "\"components\":" ws comp_arr "}" ws
comp_arr ::= "[" ws (comp ("," ws comp)*)? "]" ws
comp   ::= "{" ws "\"id\":" ws string "," ws "\"type\":" ws comp_type "," ws
           "\"label\":" ws string ("," ws pair)* "}" ws
comp_type ::= ("\"card\"" | "\"text\"" | "\"badge\"" | "\"button\"" | "\"toggle\"" |
               "\"choice_group\"" | "\"text_input\"" | "\"key_value\"" |
               "\"divider\"" | "\"progress\"") ws
pair   ::= string ":" ws value
value  ::= object | array | string | number | ("true" | "false" | "null") ws
object ::= "{" ws (pair ("," ws pair)*)? "}" ws
array  ::= "[" ws (value ("," ws value)*)? "]" ws
string ::= "\"" ([^"\\\x7F\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\"" ws
number ::= ("-"? ([0-9] | [1-9] [0-9]*)) ("." [0-9]+)? ws
ws     ::= ([ \t\n\r]*)
""".strip()

_SCHEMAS: dict[str, dict[str, Any]] = {
    "tool_call": {
        "type": "object",
        "required": ["name", "arguments"],
        "properties": {
            "name": {"type": "string"},
            "arguments": {"type": "object"},
        },
    },
    "json": {"type": "object"},
    "a2ui": {
        "type": "object",
        "required": ["version", "id", "title", "components"],
        "properties": {
            "version": {"const": "a2ui/v1"},
            "id": {"type": "string"},
            "title": {"type": "string"},
            "components": {"type": "array"},
        },
    },
}

_GRAMMARS: dict[str, str] = {
    "tool_call": TOOL_CALL_GBNF,
    "json": JSON_OBJECT_GBNF,
    "a2ui": A2UI_SURFACE_GBNF,
}

_MICRO_EXEMPLARS: dict[str, str] = {
    "tool_call": (
        'Example: User: "2+2?" -> <tool_call>\n'
        '{"name": "calculate", "arguments": {"expression": "2+2"}}\n</tool_call>'
    ),
    "json": 'Example: Return JSON only, e.g. {"answer": "42", "ok": true}.',
    "coding": (
        "Example: Return concise typed code with edge-case guard:\n"
        "def safe_div(a: float, b: float) -> float: return a / b if b else 0.0"
    ),
    "math": "Example: Show steps briefly then Final: 15% of 80 = 0.15 * 80 = 12. Final: 12",
    "fact_check": (
        "Example: Verdict: disputed | Independent sources: 2 | "
        "Note contradiction clearly with source names."
    ),
    "a2ui": (
        'Example: {"version":"a2ui/v1","id":"s1","title":"Pick mode",'
        '"components":[{"id":"c1","type":"button","label":"Enable"}]}'
    ),
}


def build_grammar_payload(mode: GrammarMode) -> dict[str, Any]:
    """Return llama-server GBNF grammar string + companion JSON Schema for `mode`."""
    clean = str(mode).strip().lower()
    if clean not in _GRAMMARS:
        raise ValueError(f"Unsupported grammar mode '{mode}'; use tool_call|json|a2ui.")
    return {
        "mode": clean,
        "grammar": _GRAMMARS[clean],
        "json_schema": _SCHEMAS[clean],
    }


def select_micro_exemplar(task_hint: str) -> str:
    """Return a compact 1-shot micro-exemplar (<= 280 chars) matching `task_hint`."""
    low = str(task_hint or "").lower()
    if any(k in low for k in ("a2ui", "card", "surface")):
        return _MICRO_EXEMPLARS["a2ui"]
    if any(k in low for k in ("tool", "function call")):
        return _MICRO_EXEMPLARS["tool_call"]
    if any(k in low for k in ("fact", "cross-check", "news", "verify claim")):
        return _MICRO_EXEMPLARS["fact_check"]
    if any(k in low for k in ("json", "schema")):
        return _MICRO_EXEMPLARS["json"]
    if any(k in low for k in ("math", "calculate", "percent", "equation", "solve")):
        return _MICRO_EXEMPLARS["math"]
    return _MICRO_EXEMPLARS["coding"]
