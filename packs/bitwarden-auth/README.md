# bitwarden-auth

Let a Hermes agent sign in to your accounts and use your passwords, tokens and 2FA codes, without
the model ever seeing them. Everything comes from your Bitwarden vault. The free Bitwarden plan is enough.

| You want the agent to... | What does it |
|---|---|
| log in to a website with a password (+ 2FA code) | Hermes' browser vault fills it from Bitwarden; skill `bitwarden-browser-login` |
| log in to a website with a passkey | the Bitwarden browser extension answers the passkey prompt; same skill |
| run a command or script that needs a password, token or 2FA code | `bwx run`, which puts the secret in the command's environment and scrubs it from the output; skill `bitwarden-cli-secrets` |
| be stopped from printing secrets by accident | plugin `bitwarden-guard` |

## Requirements

- Hermes Agent, and Python 3.9+ (`python3`)
- A Bitwarden account and the Bitwarden CLI: `brew install bitwarden-cli` or `npm install -g @bitwarden/cli`
- For passkeys: the Bitwarden browser extension, installed and logged in, in the browser Hermes drives
- macOS Keychain, or on Linux `secret-tool` (libsecret), to keep the CLI session between runs.
  On a Mac reached over SSH the login keychain is locked; `bwx unlock` notices and asks for your
  Mac login password (`security unlock-keychain`) before storing the session. Hermes itself runs in
  your desktop session, where the keychain is already unlocked.

## Install

```bash
./packs/bitwarden-auth/install.sh
bw login          # once per machine: email, master password, 2FA
bwx unlock        # asks for your master password; keeps the session in the OS keychain
hermes gateway restart
```

`install.sh` adds `packs/bitwarden-auth/skills` to `skills.external_dirs`, links the plugin into
`~/.hermes/plugins` and enables it, and links `bwx` into `~/.local/bin`. It links back to this
checkout, so `git pull` updates everything. Set `HERMES_HOME` to install into another Hermes home.

## bwx

```bash
bwx status                                   # locked / unlocked, account, last sync
bwx items github                             # matching items, never their secrets
bwx run --stdin "GitHub PAT" -- gh auth login --with-token
bwx run --env PGPASSWORD=db.example.com -- psql -h db.example.com app
bwx run --env PW=example.com --env OTP=example.com:totp -- python3 login.py
bwx lock                                     # lock the vault and forget the stored session
```

A reference is `ITEM[:FIELD]`: an item id, exact name, or a search matching one item, and the field
`password` (default), `username`, `totp`, `notes`, `uri` or `field.<custom field>`. The values
never appear in the command line, and the command's output shows `[bwx:NAME]` wherever one
would have been printed.

## What this protects, and what it does not

**Protects:** passwords, codes and session tokens stay out of the model's context: out of tool
arguments, tool output, the session database and logs. The plugin blocks the obvious ways to print a
secret (`bw get`, `bw list`, keychain reads, `cat .env`, …) and asks you before the agent writes code
that would read one.

**Does not:** sandbox the agent. A process running as your user can read anything your user can,
and that includes the stored Bitwarden session. Treat the guard as a seatbelt against mistakes and
prompt injection, not as a wall. Keep the vault locked (`bwx lock`) when you don't want the agent
to have it. Use your own judgment about which items an agent should use at all.

Your master password and 2FA are never stored by this pack. `bwx unlock` reads the master password
through a hidden prompt and hands it to `bw` through its environment. Only the session token is kept.
