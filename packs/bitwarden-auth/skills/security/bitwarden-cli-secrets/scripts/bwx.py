#!/usr/bin/env python3
"""bwx - hand Bitwarden vault secrets to commands without anyone reading them.

  bwx status                               vault state and where the session comes from
  bwx items <search> [--json]              matching items: id, name, username, URIs, TOTP/passkey flags
  bwx run --env NAME=REF [...] -- CMD ...  run CMD with secrets in its environment, output redacted
  bwx run --stdin REF -- CMD ...           same, with one secret written to CMD's stdin
  bwx sync                                 pull the latest vault from the server
  bwx unlock                               (person at a terminal) unlock and keep the session in the OS keychain
  bwx lock                                 lock the vault and forget the stored session

REF is ITEM[:FIELD]. ITEM is an item id, an exact item name, or a search term that matches one
item; FIELD is password (default), username, totp, notes, uri, or field.<custom field name>.
Secret values never reach argv, stdout or stderr: every injected value (and its URL-encoded
form) is replaced with [bwx:NAME] in the command's output.

Exit codes: the command's own code for `run`; 2 usage, 3 vault locked or logged out,
4 item or field lookup failed, 5 bw CLI or OS keychain missing.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse

SERVICE = "hermes-bwx"
ITEM_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z", re.I)
ACCOUNT = os.environ.get("USER") or os.environ.get("USERNAME") or "bwx"
FIELDS = ("password", "username", "totp", "notes", "uri")
SECRET_FIELDS = {"password", "totp", "notes"}
MIN_REDACT = 4
BW_CANDIDATES = ("/opt/homebrew/bin/bw", "/usr/local/bin/bw", "/usr/bin/bw", "/snap/bin/bw")
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
SESSION_CHARS = re.compile(r"[A-Za-z0-9+/=_-]+\Z")


class BwxError(Exception):
    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------------------- bw CLI

def bw_binary() -> str:
    found = shutil.which("bw") or next((p for p in BW_CANDIDATES if os.access(p, os.X_OK)), None)
    if not found:
        raise BwxError("Bitwarden CLI `bw` not found: install it (brew install bitwarden-cli, "
                       "or npm install -g @bitwarden/cli)", 5)
    return found


def bw(args: list[str], token: str | None, *, extra_env: dict[str, str] | None = None) -> str:
    env = dict(os.environ)
    env.pop("BW_SESSION", None)
    if token:
        env["BW_SESSION"] = token
    env.update(extra_env or {})
    proc = subprocess.run([bw_binary(), *args, "--nointeraction"], capture_output=True, text=True,
                          env=env, timeout=120)
    if proc.returncode:
        detail = (proc.stderr.strip().splitlines() or ["no error text"])[-1][:200]
        if token:
            detail = detail.replace(token, "[session]")
        raise BwxError(f"bw {args[0]} failed: {detail}", 4)
    return proc.stdout


# ------------------------------------------------------------------------------ OS keychain

def keychain_get() -> str | None:
    if sys.platform == "darwin":
        cmd = ["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"]
    elif shutil.which("secret-tool"):
        cmd = ["secret-tool", "lookup", "service", SERVICE, "account", ACCOUNT]
    else:
        return None
    proc = subprocess.run(cmd, capture_output=True, text=True)
    value = proc.stdout.strip()
    return value if proc.returncode == 0 and value else None


def keychain_set(token: str) -> None:
    if not SESSION_CHARS.match(token):
        raise BwxError("bw returned a session token in an unexpected format; not storing it", 3)
    if sys.platform == "darwin":
        # `security -i` reads the command from stdin, so the token never appears in a process list.
        line = f'add-generic-password -U -s {SERVICE} -a {ACCOUNT} -l "Bitwarden CLI session (bwx)" -w "{token}"\n'
        proc = subprocess.run(["security", "-i"], input=line, capture_output=True, text=True)
    elif shutil.which("secret-tool"):
        proc = subprocess.run(["secret-tool", "store", "--label=Bitwarden CLI session (bwx)",
                               "service", SERVICE, "account", ACCOUNT], input=token, capture_output=True, text=True)
    else:
        raise BwxError("no OS keychain found (macOS Keychain or libsecret `secret-tool`); "
                       "export BW_SESSION in your own shell instead", 5)
    if proc.returncode or keychain_get() != token:
        detail = " ".join(proc.stderr.split()).replace(token, "[session]")[-240:]
        raise BwxError(f"could not store the session in the OS keychain: {detail}".rstrip(": "), 5)


def keychain_clear() -> None:
    if sys.platform == "darwin":
        subprocess.run(["security", "delete-generic-password", "-s", SERVICE, "-a", ACCOUNT], capture_output=True)
    elif shutil.which("secret-tool"):
        subprocess.run(["secret-tool", "clear", "service", SERVICE, "account", ACCOUNT], capture_output=True)


def session() -> tuple[str | None, str]:
    if os.environ.get("BW_SESSION"):
        return os.environ["BW_SESSION"], "BW_SESSION environment variable"
    stored = keychain_get()
    return (stored, "OS keychain") if stored else (None, "none")


def vault_status(token: str | None) -> dict:
    return json.loads(bw(["status"], token))


def unlocked_session() -> str:
    token, _ = session()
    state = vault_status(token).get("status")
    if state == "unlocked" and token:
        return token
    if state == "unauthenticated":
        raise BwxError("Bitwarden CLI is logged out: the user runs `bw login`, then `bwx unlock`, in a terminal", 3)
    raise BwxError("vault is locked: ask the user to run `bwx unlock` in a terminal (it needs the master password)", 3)


# ------------------------------------------------------------------------------------ items

def parse_ref(ref: str) -> tuple[str, str]:
    head, sep, tail = ref.rpartition(":")
    if sep and head and (tail in FIELDS or tail.startswith("field.")):
        return head, tail
    return ref, "password"


def describe(item: dict) -> dict:
    login = item.get("login") or {}
    return {
        "id": item["id"],
        "name": item.get("name"),
        "username": login.get("username"),
        "uris": [u.get("uri") for u in login.get("uris") or [] if u.get("uri")],
        "totp": bool(login.get("totp")),
        "passkey": sorted({c.get("rpId") for c in login.get("fido2Credentials") or [] if c.get("rpId")}),
        "fields": [f.get("name") for f in item.get("fields") or [] if f.get("name")],
    }


def row(info: dict) -> str:
    flags = ("totp " if info["totp"] else "") + ("passkey:" + ",".join(info["passkey"]) if info["passkey"] else "")
    return (f"{info['id']}  {str(info['name'] or '')[:40]:40} {str(info['username'] or '-')[:32]:32} "
            f"{flags:24} {' '.join(info['uris'])[:70]}").rstrip()


def search_items(token: str, term: str) -> list[dict]:
    return json.loads(bw(["list", "items", "--search", term], token))


def find_item(token: str, ref: str) -> dict:
    if ITEM_ID.match(ref):
        return json.loads(bw(["get", "item", ref], token))
    items = search_items(token, ref)
    exact = [i for i in items if i["id"] == ref or (i.get("name") or "").casefold() == ref.casefold()]
    pool = exact or items
    if len(pool) == 1:
        return pool[0]
    if not pool:
        raise BwxError(f"no vault item matches {ref!r} (try `bwx items <word>`, then use the id)", 4)
    listing = "\n".join("  " + row(describe(i)) for i in pool[:20])
    raise BwxError(f"{len(pool)} vault items match {ref!r}; use the id of the one you mean:\n{listing}", 4)


def field_value(token: str, item: dict, field: str) -> str:
    login = item.get("login") or {}
    if field == "password":
        value = login.get("password")
    elif field == "username":
        value = login.get("username")
    elif field == "notes":
        value = item.get("notes")
    elif field == "uri":
        value = next((u.get("uri") for u in login.get("uris") or [] if u.get("uri")), None)
    elif field == "totp":
        value = bw(["get", "totp", item["id"]], token).strip() if login.get("totp") else None
    else:
        name = field[len("field."):]
        custom = item.get("fields") or []
        hit = next((f for f in custom if f.get("name") == name), None) or \
            next((f for f in custom if (f.get("name") or "").casefold() == name.casefold()), None)
        value = hit.get("value") if hit else None
    if not value:
        raise BwxError(f"item {item.get('name')!r} ({item['id']}) has no {field}", 4)
    return value


class Resolver:
    """Looks each item up once per invocation, however many fields are taken from it."""

    def __init__(self, token: str):
        self.token = token
        self.items: dict[str, dict] = {}

    def __call__(self, ref: str) -> tuple[str, bool]:
        head, field = parse_ref(ref)
        if head not in self.items:
            self.items[head] = find_item(self.token, head)
        return field_value(self.token, self.items[head], field), field in SECRET_FIELDS or field.startswith("field.")


# ---------------------------------------------------------------------------------- redaction

class Redactor:
    def __init__(self, secrets: dict[str, str]):
        pairs: dict[bytes, bytes] = {}
        for name, value in secrets.items():
            tag = f"[bwx:{name}]".encode()
            forms = {value, urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)}
            forms.update(line.strip() for line in value.splitlines())
            for form in forms:
                if len(form) >= MIN_REDACT:
                    pairs.setdefault(form.encode(), tag)
        self.pairs = sorted(pairs.items(), key=lambda kv: len(kv[0]), reverse=True)

    def __call__(self, data: bytes) -> bytes:
        for needle, tag in self.pairs:
            data = data.replace(needle, tag)
        return data


def pump(source, sink, redact: Redactor) -> None:
    for line in iter(source.readline, b""):
        sink.write(redact(line))
        sink.flush()
    source.close()


# ------------------------------------------------------------------------------------ commands

def cmd_status(_: argparse.Namespace) -> int:
    token, origin = session()
    st = vault_status(token)
    print(f"vault {st.get('status')} · account {st.get('userEmail') or '-'} · server {st.get('serverUrl') or 'bitwarden.com'}"
          f" · last sync {st.get('lastSync') or 'never'} · session from {origin}")
    return 0 if st.get("status") == "unlocked" else 3


def cmd_items(a: argparse.Namespace) -> int:
    rows = [describe(i) for i in search_items(unlocked_session(), a.search)]
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for info in rows:
            print(row(info))
        print(f"{len(rows)} item(s) for {a.search!r}")
    return 0 if rows else 4


def cmd_sync(_: argparse.Namespace) -> int:
    bw(["sync"], unlocked_session())
    print("vault synced")
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        raise BwxError("nothing to run: bwx run --env NAME=REF -- <command> [args...]", 2)
    if not a.env and not a.stdin:
        raise BwxError("give at least one --env NAME=REF or --stdin REF", 2)
    resolve = Resolver(unlocked_session())
    env = dict(os.environ)
    env.pop("BW_SESSION", None)
    hidden: dict[str, str] = {}
    for spec in a.env:
        name, sep, ref = spec.partition("=")
        if not sep or not ENV_NAME.match(name) or not ref:
            raise BwxError(f"--env wants NAME=REF, got {spec!r}", 2)
        value, secret = resolve(ref)
        env[name] = value
        if secret:
            hidden[name] = value
    stdin_value = None
    if a.stdin:
        stdin_value, _ = resolve(a.stdin)
        hidden["stdin"] = stdin_value
    redact = Redactor(hidden)
    try:
        proc = subprocess.Popen(command, env=env, stdin=subprocess.PIPE if stdin_value is not None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise BwxError(f"command not found: {command[0]}", 127) from None
    threads = [threading.Thread(target=pump, args=(proc.stdout, sys.stdout.buffer, redact), daemon=True),
               threading.Thread(target=pump, args=(proc.stderr, sys.stderr.buffer, redact), daemon=True)]
    for thread in threads:
        thread.start()
    if stdin_value is not None:
        try:
            proc.stdin.write(stdin_value.encode() + b"\n")
            proc.stdin.close()
        except BrokenPipeError:
            pass
    try:
        code = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        code = proc.wait()
    for thread in threads:
        thread.join()
    return code


def cmd_unlock(_: argparse.Namespace) -> int:
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        raise BwxError("`bwx unlock` is for a person at a terminal: it asks for the master password", 2)
    if vault_status(None).get("status") == "unauthenticated":
        raise BwxError("Bitwarden CLI is logged out: run `bw login` first (email, master password, 2FA)", 3)
    password = getpass.getpass("Bitwarden master password (hidden): ")
    try:
        token = bw(["unlock", "--raw", "--passwordenv", "BWX_MASTER_PASSWORD"], None,
                   extra_env={"BWX_MASTER_PASSWORD": password}).strip()
    except BwxError:
        raise BwxError("unlock failed: wrong master password, or bw could not reach the server", 3) from None
    finally:
        del password
    try:
        keychain_set(token)
    except BwxError as exc:
        if sys.platform != "darwin" or "-25308" not in str(exc):
            raise
        # Over SSH the login keychain stays locked; unlock it with the Mac login password, then retry.
        print("The macOS login keychain is locked in this session (SSH). Unlock it with your Mac login password:",
              file=sys.stderr)
        if subprocess.run(["security", "unlock-keychain"]).returncode:
            raise BwxError("login keychain stayed locked; the Bitwarden session was not stored", 5) from None
        keychain_set(token)
    print(f"vault unlocked; the session is in the OS keychain (service {SERVICE}). `bwx lock` clears it.")
    return 0


def cmd_lock(_: argparse.Namespace) -> int:
    token, _ = session()
    if token:
        try:
            bw(["lock"], token)
        except BwxError:
            pass
    keychain_clear()
    print("vault locked; stored session removed")
    return 0


def main(argv: list[str] | None = None) -> int:
    doc_head, doc_body = __doc__.split("\n\n", 1)
    parser = argparse.ArgumentParser(prog="bwx", description=doc_head,
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=doc_body)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(func=cmd_status)
    items = sub.add_parser("items")
    items.add_argument("search")
    items.add_argument("--json", action="store_true")
    items.set_defaults(func=cmd_items)
    sub.add_parser("sync").set_defaults(func=cmd_sync)
    run = sub.add_parser("run")
    run.add_argument("--env", action="append", default=[], metavar="NAME=REF")
    run.add_argument("--stdin", metavar="REF")
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(func=cmd_run)
    sub.add_parser("unlock").set_defaults(func=cmd_unlock)
    sub.add_parser("lock").set_defaults(func=cmd_lock)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BwxError as exc:
        print(f"bwx: {exc}", file=sys.stderr)
        return exc.code
    except subprocess.TimeoutExpired:
        print("bwx: bw did not answer within 120s", file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
