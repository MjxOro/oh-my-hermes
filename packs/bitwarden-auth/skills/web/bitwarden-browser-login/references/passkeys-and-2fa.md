# Passkeys and 2FA checkpoints

The two steps a password cannot finish. Neither is scriptable end to end. What helps is recognising
the screen fast and handing the user the exact action.

## Does the site even take a password?

Bitwarden items carry passkeys in `login.fido2Credentials`. `bwx items <site>` shows them as
`passkey:<rpId>` without printing anything secret:

```bash
bwx items example.com
```

A passkey for the site's rpId means the site may skip the password step entirely and offer no "use
password instead" link. Check the site's own flow before hunting for a stale password.

## What a passkey-gated login looks like

After the identifier step the site lands on a dedicated passkey screen ("Sign in with passkey",
often a spinner). The spinner is the ceremony pending. It is not a hung page.

- Do not click the page while it is up: a trusted click cancels the ceremony and the flow drops back to
  the landing page with no error.
- A hidden 0×0 button on that screen is usually the cancel/back trigger. Leave it alone.
- The dialog belongs to the browser (platform authenticator or provider list), not the page. Bring
  the browser window to the front first. Window focus problems make it flaky.
- The outcome may need the user physically: Touch ID, a phone approval, a hardware key. Say so once
  and let them act.

## Bitwarden extension as the passkey provider

An **unlocked** Bitwarden extension in the same browser profile answers the ceremony without Touch ID.

- The extension is per profile: installed *and* logged in inside the browser Hermes drives. A profile
  that never used it shows the extension's **login** screen (email → master password → 2FA), which is a
  full sign-in, not an unlock. That is the user's.
- Its passkey prompt opens as a separate popout window (`popup/index.html?...singleActionPopout=vault_Fido2Popout...`).
  CDP and Playwright cannot open, read or click another extension's pages. Reach it with OS-level
  control (accessibility / computer use), or ask the user to click it.
- In the popout, choose the row for the intended item (`Passkey Item - <site>`). Several items for one
  site exist often enough: check the name before choosing.
- Offer the durable option when the site shows it: "don't ask again on this device".

## Codes are the user's unless a vault holds the seed

- A Bitwarden item with an authenticator key (TOTP seed): `browser_vault_enter_code` generates and
  enters the code. For a CLI or script, `bwx run --env OTP=<item>:totp -- ...`.
- A code sent by SMS, email or an authenticator app the vault does not hold: `browser_vault_enter_code`
  asks the user in their UI. Never ask for a code in chat, never type one with the browser's input
  tool, never accept one pasted into chat.
- "Approve on your phone" / hardware key: tell the user, then wait for the page to move on.
