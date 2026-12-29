"""As much of the Model Context Protocol as a server of tools over stdin and stdout needs.

The usual library takes two seconds to load and some 40 MB, in every conversation that is open.
"""
from __future__ import annotations

import inspect
import json
import sys
import traceback

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # the newest first
TYPES = {"str": {"type": "string"}, "int": {"type": "integer"}, "bool": {"type": "boolean"}, "list[str] | None": {"type": "array", "items": {"type": "string"}}}


def _fit(value, kind: str, name: str):
    """As the tool wants it: some programs send a number or a list as text."""
    if kind == "str":
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if kind == "bool":
        return str(value).lower() in {"true", "1", "yes"}
    if kind == "int":
        try:
            return int(value)
        except (ValueError, TypeError):
            raise ValueError(f"{name} must be a number") from None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            pass  # one word that forgot its list
    return value if isinstance(value, list) else [value]


class Server:
    def __init__(self, name: str, version: str, instructions: str):
        self.about = {"capabilities": {"tools": {}}, "serverInfo": {"name": name, "version": version}, "instructions": instructions}
        self.tools: dict = {}
        self.listed: list[dict] = []

    def tool(self, function, listed: bool = True, **hints):
        """The name, the types and the text come from the function. listed: whether an AI sees it."""
        parameters = inspect.signature(function).parameters
        self.tools[function.__name__] = function, parameters
        if listed:
            shape = {n: TYPES[p.annotation] | ({} if p.default in (p.empty, None, "") else {"default": p.default}) for n, p in parameters.items()}
            self.listed.append({"name": function.__name__, "description": inspect.getdoc(function), "annotations": hints, "inputSchema": {
                "type": "object", "properties": shape, "required": [n for n, p in parameters.items() if p.default is p.empty]}})
        return function

    def call(self, name: str, given: dict) -> dict:
        function, parameters = self.tools[name]
        try:
            if missing := [n for n, p in parameters.items() if p.default is p.empty and given.get(n) is None]:
                raise ValueError(f"Missing: {', '.join(missing)}")
            answer = function(**{n: _fit(given[n], p.annotation, n) for n, p in parameters.items() if given.get(n) is not None})
            return {"content": [{"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)}], "isError": False}
        except Exception as error:  # noqa: BLE001 - the conversation goes on, and the AI reads what was wrong
            if not isinstance(error, (ValueError, KeyError, OSError)):
                traceback.print_exc()
            return {"content": [{"type": "text", "text": str(error.args[0] if isinstance(error, KeyError) and error.args else error) or type(error).__name__}], "isError": True}

    def answer(self, message) -> dict | None:
        def failed(code: int, why: str) -> dict:
            return {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None, "error": {"code": code, "message": why}}
        if not isinstance(message, dict):
            return failed(-32600, "Not a request")
        method, params = message.get("method"), message.get("params") or {}
        if method is None or message.get("id") is None:  # an answer or a notification
            return None
        if method == "initialize":
            wanted = params.get("protocolVersion")
            result = {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], **self.about}
        elif method == "tools/list":
            result = {"tools": self.listed}
        elif method == "tools/call":
            if params.get("name") not in self.tools:
                return failed(-32602, f"Unknown tool: {params.get('name')}")
            result = self.call(params["name"], params.get("arguments") or {})
        elif method == "ping":
            result = {}
        else:
            return failed(-32601, f"Unknown method: {method}")
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def run(self) -> None:
        """One line of JSON is one message, until the program closes our input."""
        lines, out = sys.stdin.buffer, sys.stdout.buffer
        sys.stdout = sys.stderr  # what prints by mistake must not get in between
        for line in lines:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError:
                answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Not JSON"}}
            else:
                answer = [a for m in message if (a := self.answer(m))] if isinstance(message, list) and message else self.answer(message)
            if answer:
                try:
                    out.write(json.dumps(answer).encode() + b"\n")
                    out.flush()
                except OSError:  # nobody listens any more
                    return
