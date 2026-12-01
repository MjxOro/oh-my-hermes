"""bitwarden-guard: keep vault secrets out of the model's context.

A `pre_tool_call` policy hook:

- `terminal` / `execute_code` calls that would print a secret are blocked: `bw get|list|export|unlock|
  login|serve|receive`, `bws secret|run`, keychain reads (`security find-*-password`, `secret-tool
  lookup`), anything naming a vault session or bootstrap token, and reading `.env` files.
- `read_file` / `search_files` on a `.env` file are blocked.
- `write_file` / `patch` content that would read those secrets goes to the human-approval gate, so a
  script cannot be written past the block without the user saying yes.

This is a guardrail against accidental exposure and casual prompt injection, not a sandbox: code the
user already approved, or a binary that reads the vault itself, is outside its view.
"""
from __future__ import annotations

import os
import re

STEER = ("Give a command a vault secret with `bwx run --env NAME=<item>[:field] -- <command>` "
         "(or `--stdin <item>`); list items with `bwx items <search>`; sign in to websites with "
         "browser_vault_fill. A locked vault is the user's to unlock (`bwx unlock` in their terminal).")

_FLAGS = r"(?:\s+--?[\w-]+(?:=\S+|\s+(?!-)\S+)?)*"
RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bbw" + _FLAGS + r"\s+(?:get|list|export|unlock|login|serve|receive)\b"),
     "`bw` would print vault items or credentials"),
    (re.compile(r"""["']bw["']\s*,\s*(?:["']--?[\w-]+["']\s*,\s*)*["'](?:get|list|export|unlock|login|serve|receive)["']"""),
     "code that runs `bw` would print vault items or credentials"),
    (re.compile(r"\bbws" + _FLAGS + r"\s+(?:secret|run)\b"),
     "`bws` would print Secrets Manager values"),
    (re.compile(r"\bsecurity\s+(?:find-generic-password|find-internet-password|dump-keychain|export)\b"),
     "reading the macOS Keychain would print a secret"),
    (re.compile(r"\bsecret-tool\s+(?:lookup|search)\b"),
     "reading the OS keyring would print a secret"),
    (re.compile(r"\b(?:BW_SESSION|BWS_ACCESS_TOKEN|BW_CLIENTSECRET|BW_PASSWORD|BITWARDEN_PASS\w*|BITWARDEN_TOTP\w*|OP_SERVICE_ACCOUNT_TOKEN)\b"),
     "the command names a vault session or bootstrap token"),
    (re.compile(r"\b(?:cat|less|more|head|tail|tac|nl|bat|grep|egrep|fgrep|rg|ag|sed|awk|strings|xxd|od|hexdump|base64|cp|scp|rsync|source)\b"
                r"[^|;&\n]*?(?:^|[\s/~\"'=])\.env(?!\.(?:example|sample|template|dist)\b)(?:\.[\w.-]+)?(?![\w.-])"),
     "the command reads a .env file"),
    (re.compile(r"(?:^|[\s;&|(])\.\s+[^|;&\n]*?\.env(?!\.(?:example|sample|template|dist)\b)(?:\.[\w.-]+)?(?![\w.-])"),
     "the command sources a .env file"),
)

SHELL_TOOLS = {"terminal": "command", "execute_code": "code"}
FILE_READ_TOOLS = {"read_file": "path", "search_files": "path"}
WRITE_TOOLS = {"write_file", "patch"}
_ENV_FILE = re.compile(r"\.env(?:\.[\w.-]+)?\Z")
_ENV_TEMPLATE = re.compile(r"\.env\.(?:example|sample|template|dist)\Z")


def violation(text: str) -> str | None:
    """The reason `text` would expose a secret, or None."""
    for pattern, reason in RULES:
        if pattern.search(text):
            return reason
    return None


def _is_env_file(path: str) -> bool:
    name = os.path.basename(path.rstrip("/"))
    return bool(_ENV_FILE.match(name)) and not _ENV_TEMPLATE.match(name)


def check(tool_name: str, args: dict) -> dict | None:
    if tool_name in SHELL_TOOLS:
        reason = violation(str(args.get(SHELL_TOOLS[tool_name]) or ""))
        if reason:
            return {"action": "block", "message": f"bitwarden-guard blocked this: {reason}. {STEER}"}
    elif tool_name in FILE_READ_TOOLS:
        if _is_env_file(str(args.get(FILE_READ_TOOLS[tool_name]) or "")):
            return {"action": "block", "message": f"bitwarden-guard blocked this: .env files hold secrets. {STEER}"}
    elif tool_name in WRITE_TOOLS:
        text = "\n".join(v for v in args.values() if isinstance(v, str))
        reason = violation(text)
        if reason:
            return {"action": "approve", "rule_key": "bitwarden-guard:write",
                    "message": f"The agent is writing code where {reason}. Allow only if you expect this script "
                               "to handle secrets itself without printing them."}
    return None


def _on_pre_tool_call(tool_name: str = "", args: dict | None = None, task_id: str = "", **kwargs):
    return check(tool_name, args if isinstance(args, dict) else {})


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
