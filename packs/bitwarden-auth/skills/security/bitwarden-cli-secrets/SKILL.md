---
name: bitwarden-cli-secrets
description: "Use when a command, script, CLI login or cron job needs a password, token, API key or 2FA code from the user's Bitwarden vault."
version: 1.0.0
author: oh-my-hermes contributors
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [Bitwarden, Secrets, Passwords, CLI, TOTP, Security]
    related_skills: [bitwarden-browser-login]
---

# Bitwarden secrets for commands, without seeing them

A secret the agent reads becomes part of the transcript, the session database and every later
model call. So the agent never reads one. It names the vault item, and `bwx` puts the value
straight into the command's environment or stdin and scrubs it from the output.

## Pick the path

| The secret is... | Path |
|---|---|
| a website login in a browser | `bitwarden-browser-login` skill (Hermes' browser vault + the Bitwarden extension) |
| needed by one command or script run | `bwx run` (below) |
| an API key Hermes itself needs at startup (model providers, bot tokens) | Bitwarden Secrets Manager: the user runs `hermes secrets bitwarden setup` once (free tier is enough) |

## bwx run

```bash
bwx run --env NAME=REF [--env NAME2=REF2 ...] [--stdin REF] -- <command> [args...]
```

`REF` is `ITEM[:FIELD]`:

- `ITEM`: an item id (best), an exact item name, or a search term that matches exactly one item.
- `FIELD`: `password` (default), `username`, `totp` (the current 6-digit code), `notes`, `uri`, or
  `field.<custom field name>`.

The command sees `$NAME` in its environment. Every secret value, and its URL-encoded form, is
replaced with `[bwx:NAME]` in what the command prints. The exit code is the command's own.

Put the secret where the tool reads it. Never paste it into an argument:

```bash
# tools that read a password or token from stdin
bwx run --stdin "GitHub PAT" -- gh auth login --with-token
bwx run --stdin registry.example.com -- docker login registry.example.com -u deploy --password-stdin

# tools that read an environment variable
bwx run --env PGPASSWORD=db.example.com -- psql -h db.example.com -U app app
bwx run --env HOMEASSISTANT_TOKEN="Home Assistant:field.token" -- python3 ~/scripts/ha_sync.py

# an HTTP header: let the child shell expand the variable, so the value is never in your command
bwx run --env TOKEN="Example API:field.api_key" -- sh -c 'curl -fsS -H "Authorization: Bearer $TOKEN" https://api.example.com/me'

# a password plus its current 2FA code
bwx run --env PW=example.com --env OTP=example.com:totp -- python3 login.py
```

A script that needs a secret reads it from its environment (`os.environ["PW"]`), never from a
file, and never prints it. Wrap the script in `bwx run` from the cron job or the caller.

## Finding the item

```bash
bwx items github          # id, name, username, URIs, totp / passkey flags: never a secret
bwx items github --json
bwx status                # locked / unlocked, account, last sync, where the session comes from
bwx sync                  # after the user adds or edits an item in Bitwarden
```

Several items match one site? Ask the user which account they mean, then use that item's id.
Never guess from the first match.

## When the vault is locked

`bwx` exits 3 with `vault is locked` or `logged out`. Unlocking needs the master password, and
that is the user's alone. Tell them in one line and wait:

> Bitwarden is locked. Run `bwx unlock` in a terminal on <this machine> (it asks for your master password).

First time on a machine they also run `bw login` (email, master password, 2FA). `bwx unlock`
stores the session token in the OS keychain (macOS Keychain or libsecret), so scripts and cron
jobs keep working until `bwx lock`. Never ask for the master password, a 2FA code or the session
token in chat, and never accept one there.

## Rules

- Never run `bw get`, `bw list`, `bw export`, `bws secret`, keychain reads, or `cat`/`grep` on a
  `.env` file. They print secrets into the transcript. The `bitwarden-guard` plugin blocks them;
  do not try to work around a block (a script, an alias, another binary). Use `bwx`.
- Never `echo`, `printenv`, log, or write to a file a variable that `bwx run` set.
- Never put a secret in a command line, URL, commit, issue, or chat message.
- If a secret did reach the transcript, say so plainly and tell the user to rotate it in
  Bitwarden. Do not repeat it.
- `[bwx:NAME]` in output means the redaction worked. It is not an error.

## Exit codes

| Code | Meaning |
|---|---|
| command's own | `bwx run` ran the command |
| 2 | usage error |
| 3 | vault locked or Bitwarden CLI logged out (the user's to fix) |
| 4 | no item / several items / item lacks that field: read the message, pick an id |
| 5 | `bw` or the OS keychain is missing |
| 127 | the command after `--` was not found |
