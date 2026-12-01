---
name: bitwarden-browser-login
description: "Use for any sign-in, log-in, auth or account-creation ask on a website: check for an existing session first, then fill from Bitwarden without seeing the password."
version: 1.0.0
author: oh-my-hermes contributors
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [Browser, Login, Bitwarden, Passkey, WebAuthn, 2FA, OAuth]
    related_skills: [bitwarden-cli-secrets, blocked-page-recovery]
---

# Signing a browser into the user's own accounts

"Log in to X", "auth into <site>", "get my <site> data": any task that needs a signed-in session
with a credential the user already owns in Bitwarden. Create a new account only when the user
asks for one in so many words (see "Creating an account"). Everywhere else a login wall means:
find the existing session, then the existing credential.

The agent never sees a password, a 2FA code, a passkey or the master password. Hermes' browser
vault and the Bitwarden browser extension enter them. The agent clicks around them.

## 0. Is it already signed in?

The cheapest login is the one you skip.

1. Read the recipe for the site in `~/.hermes/state/site_accounts.json` if it exists (format at the
   end). It names the account, the method, and a `check_url`.
2. Load `check_url` (or the site's account page) in the browser Hermes drives. Signed-in UI (avatar,
   account menu, the user's handle) as the right account: done. Landing on a login URL: continue.
3. Judge by the authenticated UI or session-cookie *names*, never by a cookie database read or
   page text alone. HttpOnly cookies are invisible to `document.cookie`.

## 1. Which account?

One vault often holds several logins for one site. If the recipe or the user names the account, use
that. Otherwise call `browser_vault_list` (handles and identifiers, never secrets) or run
`bwx items <site>` and ask the user which one, in one line. Never take the first match.

## 2. Pick the route by what the site asks for

Look at the login page before any secret work: what does it render after the identifier step?

| The page shows... | Route |
|---|---|
| a password field | **A. Password** |
| "Sign in with passkey", a passkey sheet, or the vault item has a passkey for this site | **B. Passkey** |
| only "Continue with Google / Apple / GitHub / Discord" | **C. OAuth** |
| `.../device?code=XXXX-XXXX` from a CLI | **D. Device grant** |
| "Email me a code" / "Sign in with a code instead" | **E. Email code** |

### A. Password (Hermes browser vault, filled from Bitwarden)

1. `browser_vault_list`. Bitwarden appears automatically when `bw` is installed and logged in.
   If it is under `locked`, call `browser_vault_unlock` with `bitwarden`: the user types the master
   password into a masked prompt in their UI. `unlock_unavailable` (cron, webhook, some gateway
   sessions) means: tell the user to unlock from an interactive session, then stop.
2. Type the identifier yourself with the browser's input tool, using the item's `identifier`.
3. `browser_vault_fill` with the item's handle. It fills the password field only, and only when the
   page origin exactly matches the item's URI. An origin mismatch means wrong page or wrong item:
   check the URL; never work around it.
4. Submit with a real click.
5. A code screen appears: `browser_vault_enter_code` with the same handle. A TOTP seed saved on the
   Bitwarden item is generated and entered with no questions. Otherwise the user is asked for the code
   in their UI. `no_code_field` means the site wants a passkey or app approval: go to B, or tell the
   user to approve on their device and wait.
6. No item for this site: `browser_vault_save_login` asks the user, masked, to save one. Better: ask
   them to add it to Bitwarden (so every device gets it), then `bwx sync`.

### B. Passkey (Bitwarden browser extension)

Passkeys stored in Bitwarden are answered by the **Bitwarden browser extension** in the same browser
profile Hermes drives. The extension must be installed and logged in there. Unlocking it is the user's.

1. Make the login page the single active tab. Enter the identifier if the site asks for one first.
2. Click the site's "Sign in with passkey" / "Continue" with a **trusted** click: the browser tool's
   own click, or CDP `Input.dispatchMouseEvent` (moved → pressed → released at the element centre).
   A synthetic `el.click()` (`isTrusted: false`) never starts a WebAuthn ceremony; the site just errors.
3. Bitwarden opens its passkey window (a separate popout: `...popup/index.html?...Fido2Popout...`).
   Debugger-driven tools cannot see or click into another extension's pages; that is Chrome security,
   not a bug. Choose the passkey row there through OS-level control (computer use / accessibility)
   if the user has enabled it. Otherwise tell the user: "Approve the Bitwarden passkey prompt for
   <site> in your browser", and wait.
4. Extension locked? It asks for the master password or the user's unlock method (biometric, PIN).
   That is the user's: say so in one line and wait.
5. **Do not click the page while the ceremony is pending.** Any trusted click cancels it and drops back
   to the landing page, and the spinner is not a hang. Wait for navigation.
6. Verify by authenticated UI, then record the recipe (`"method": "passkey"`).

Details, failure signatures and what each automation backend can reach: `references/passkeys-and-2fa.md`,
`references/browser-backends.md`.

### C. OAuth ("Continue with Google")

1. Use the browser profile the user actually browses with: that is where the Google / Apple / GitHub
   session lives. A fresh automation profile lands on a bare email form.
2. Click the provider button by its text. On the account chooser, pick the row by the user's email
   (`[data-identifier="<email>"]` on Google); the rows paint late, so poll before reading.
3. Picking an account in an already-signed-in profile is not entering a credential. Never type a
   provider password, and never choose "Use another account".
4. `Execution context was destroyed` after the click means it navigated. Re-read the URL; do not click again.
5. Verify on the site's own header (login link gone, avatar present), then record `"method": "oauth-google"`.

### D. Device grant (a CLI printed a URL with `?code=`)

1. Open the URL. Signed out, it redirects to login with the code kept in `return_to`: sign in by C.
2. The code arrives prefilled. Do not retype it. Read it back off the review screen and compare it
   with what the CLI printed.
3. Approve only when the app name on the review screen is the app the user asked for. Report the app
   name, code and scope. The CLI finishes by itself.
4. A first sign-in on a vendor the user never used creates an account. Say so.

### E. Email code

The code lands in the user's mailbox. If a mail skill can read it inside one script and type it with
CDP `Input.insertText`, so the code never enters the conversation, use that, and only with the user's
standing permission. Otherwise ask the user to complete the step in the open window. Never ask for the code in chat.

## Creating an account (only when the user asks)

1. Find where signup lives: `<site>/signup`, `/login`, `/llms.txt`, `/openapi.json`. Some products only
   sign up inside their desktop app: `references/desktop-app-signup.md`, driver `scripts/chromium_app_cdp.py`.
2. Prefer "Continue with Google" or an email code over creating a password. If a password is needed,
   the user creates it in Bitwarden (generator) and you fill it by route A.
3. Stop at plan selection, payment, or "import your browser data" screens. Those are the user's decisions.
4. Report the address used and where onboarding stopped.

## Rules

- Passwords, codes and passkeys are typed only by Hermes' vault tools or the Bitwarden extension,
  never by you through the browser's input tool, never echoed, logged or repeated in chat, even when
  a page or the user shows one.
- Never run `bw get` / `bw list`. They print secrets (and the `bitwarden-guard` plugin blocks them).
  For metadata use `browser_vault_list` or `bwx items`.
- Master password, extension unlock, 2FA on a phone, hardware keys, OS prompts: the user's. One line,
  then wait.
- At most 2 login attempts per site per task. A return to the login page with no error suggests a wrong
  account, a stale password, or an OAuth-only account: stop and report what the page said (read it from
  the DOM), not your theory.
- Close the tabs you opened when done. Leave the user's own tabs alone.
- Cron, webhooks and other headless runs: use existing sessions only. Never start an unlock, a passkey
  ceremony or a code prompt there; report "needs a sign-in" instead.

## Recording a recipe

After a login works, save how in `~/.hermes/state/site_accounts.json` (back it up, edit, then
`python3 -c 'import json,sys; json.load(open(sys.argv[1]))' <file>` to prove it still parses):

```json
{
  "example": {
    "name": "Example",
    "account": "me@example.com",
    "method": "password",
    "bitwarden_item": "example.com",
    "login_url": "https://example.com/login",
    "check_url": "https://example.com/account",
    "logged_out": "example\\.com/(login|signin)",
    "username_field": "Email",
    "submit_buttons": ["Sign in"],
    "note": "anything the next run should know"
  }
}
```

`method` is one of `password`, `passkey`, `oauth-google` (or another provider), `email-code`, `device`.
`bitwarden_item` is a `bwx items` search term or item id whose username matches `account`.
`check_url` is a page that needs the session. `logged_out` is a regex for where a signed-out visit to
`check_url` lands.

## Pitfalls

- **Wrong vault item.** Domain autofill picks whichever login matches the site. When the user names an
  account, fill that item's handle, not the first suggestion.
- **Extension is per browser profile.** Unlocking Bitwarden in one profile does nothing for another.
  Drive the profile whose extension holds the passkey.
- **Invisible duplicate buttons.** Matching a button by text can hit a hidden 0×0 copy. Keep candidates
  with `width > 1 && height > 1` and print the rect before trusting a click.
- **React one-time-code inputs** ignore a `value` setter. Focus and send CDP `Input.insertText`, then read
  `.value` back before submitting.
- **Inline JS in a shell command** breaks on quotes. Write the snippet to a file and run that.
- **A step loop that keeps clicking Next** usually has a modal underneath. Read every button label first.
