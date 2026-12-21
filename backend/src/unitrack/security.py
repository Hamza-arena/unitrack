"""Security boundaries for UniTrack backend.

Rules enforced here:
- Credentials (passwords, tokens, cookies) are NEVER stored in the backend
  database or in adapter configs.  They belong in platform secure storage
  (phone Keychain/Keystore) behind the CredentialStore interface; the
  backend only ever receives a short-lived session handle from the client.
- AI-generated parser *code* (if used at all) must pass an AST allowlist:
  no imports beyond re/datetime, no dunder access, no open/eval/exec/
  compile/__import__, no attribute access to os/sys/subprocess/socket.
  It then runs with restricted builtins.  Declarative parser configs
  (parser_config.py) are preferred precisely because they need none of this.
"""
from __future__ import annotations

import ast
import re
from typing import Optional, Protocol, runtime_checkable

from .models import ValidationError

CREDENTIAL_KEYS = {
    "password", "passwd", "pwd", "token", "access_token", "refresh_token",
    "secret", "api_key", "apikey", "cookie", "cookies", "session",
    "session_id", "authorization", "credential", "credentials", "otp",
}


def assert_no_credentials(payload: object, path: str = "config") -> None:
    """Reject any nested dict/list containing credential-looking keys."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalised = re.sub(r"[^a-z]", "", key.lower()) if isinstance(key, str) else ""
            if normalised in {re.sub(r"[^a-z]", "", k) for k in CREDENTIAL_KEYS}:
                raise ValidationError(
                    f"{path}.{key}: credentials must never be stored in "
                    "backend config/database; use platform secure storage")
            assert_no_credentials(value, f"{path}.{key}")
    elif isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            assert_no_credentials(value, f"{path}[{index}]")


@runtime_checkable
class CredentialStore(Protocol):
    """Platform secure storage (Keychain/Keystore) as seen by the backend.

    The backend may ask whether a credential exists and may receive a
    session handle for one sync; it never persists the secret itself.
    """

    def has_credential(self, student_id: str, uni_id: str) -> bool: ...
    def session_handle(self, student_id: str, uni_id: str) -> Optional[str]: ...
    def delete_credential(self, student_id: str, uni_id: str) -> None: ...


class DictCredentialStore:
    """In-memory CredentialStore for tests/demo only.  Never persisted."""

    def __init__(self) -> None:
        self._handles: dict[tuple[str, str], str] = {}

    def put_session_handle(self, student_id: str, uni_id: str, handle: str) -> None:
        self._handles[(student_id, uni_id)] = handle

    def has_credential(self, student_id: str, uni_id: str) -> bool:
        return (student_id, uni_id) in self._handles

    def session_handle(self, student_id: str, uni_id: str) -> Optional[str]:
        return self._handles.get((student_id, uni_id))

    def delete_credential(self, student_id: str, uni_id: str) -> None:
        self._handles.pop((student_id, uni_id), None)


# ---------------------------------------------------------------------------
# Generated-code allowlist + restricted execution
# ---------------------------------------------------------------------------

_ALLOWED_IMPORTS = {"re", "datetime"}
_BANNED_NAMES = {
    "open", "eval", "exec", "compile", "__import__", "input", "globals",
    "locals", "vars", "getattr", "setattr", "delattr", "breakpoint",
    "help", "exit", "quit", "memoryview",
}
_BANNED_ATTRS = {
    "__class__", "__subclasses__", "__dict__", "__globals__", "__code__",
    "__builtins__", "__import__", "system", "popen", "socket", "urlopen",
    "format", "format_map", "mro", "func_globals",
}


class UnsafeGeneratedCode(ValidationError):
    """Generated parser code failed the allowlist."""


def validate_generated_code(code: str) -> None:
    """AST allowlist check.  Raises UnsafeGeneratedCode on anything risky."""
    if not isinstance(code, str) or not code.strip():
        raise UnsafeGeneratedCode("generated code is empty")
    if len(code) > 50_000:
        raise UnsafeGeneratedCode("generated code too large")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise UnsafeGeneratedCode(f"generated code does not parse: {exc}") from exc
    if sum(1 for _ in ast.walk(tree)) > 2000:
        raise UnsafeGeneratedCode("generated code too complex")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in _ALLOWED_IMPORTS:
                    raise UnsafeGeneratedCode(f"import not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in _ALLOWED_IMPORTS:
                raise UnsafeGeneratedCode(f"import not allowed: {node.module}")
        elif isinstance(node, ast.Name):
            if node.id in _BANNED_NAMES or node.id.startswith("__"):
                raise UnsafeGeneratedCode(f"name not allowed: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr in _BANNED_ATTRS or node.attr.startswith("__"):
                raise UnsafeGeneratedCode(f"attribute not allowed: {node.attr}")
        elif isinstance(node, ast.While):
            raise UnsafeGeneratedCode("while loops not allowed (hang risk)")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            raise UnsafeGeneratedCode("global/nonlocal not allowed")


_SAFE_BUILTINS = {
    "len": len, "range": range, "enumerate": enumerate, "zip": zip,
    "sorted": sorted, "min": min, "max": max, "sum": sum, "abs": abs,
    "int": int, "float": float, "str": str, "bool": bool, "list": list,
    "dict": dict, "set": set, "tuple": tuple, "isinstance": isinstance,
    "True": True, "False": False, "None": None,
}


def run_generated_parser(code: str, html: str, *, function_name: str = "parse"):
    """Run allowlisted generated code in a restricted namespace.

    The function receives only the HTML string.  No file/network/OS access
    is available: builtins are a small safe set and imports were already
    restricted by validate_generated_code.
    """
    validate_generated_code(code)
    import datetime as _datetime
    import re as _re

    def _restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name.split(".")[0] not in _ALLOWED_IMPORTS:
            raise ImportError(f"import not allowed: {name}")
        return {"re": _re, "datetime": _datetime}[name.split(".")[0]]

    builtins = dict(_SAFE_BUILTINS)
    builtins["__import__"] = _restricted_import
    namespace: dict = {"__builtins__": builtins,
                       "re": _re, "datetime": _datetime}
    exec(compile(code, "<generated-parser>", "exec"), namespace)  # noqa: S102
    fn = namespace.get(function_name)
    if not callable(fn):
        raise UnsafeGeneratedCode(f"generated code defines no {function_name}()")
    return fn(html)
