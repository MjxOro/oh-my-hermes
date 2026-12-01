# What each automation layer can reach during a login

No single tool covers a whole passkey login. Use the layers in order and know where each one stops.
Escalate to the next layer only when the one above provably fails.

| Layer | Tool | Covers | Hard stop |
|---|---|---|---|
| 1. Page | the browser tool, Playwright, raw CDP | navigate, read the DOM, type identifiers, network capture, screenshots | gesture-gated actions (WebAuthn), extension pages |
| 2. Trusted input | CDP `Input.dispatchMouseEvent` / the browser tool's real click | buttons gated on `event.isTrusted`: passkey sign-in, some captchas | the native or extension prompt that follows |
| 3. OS level | computer use / accessibility | extension popouts (Bitwarden unlock and passkey choice), native passkey sheets, OS permission dialogs | nothing in the GUI, but secrets typed here are still the user's |

## Chrome's cross-extension boundary

Debugger-based tools are blocked from another extension's pages on every path: opening a
`chrome-extension://` URL in a tab, navigating a tab to it, or attaching to a tab already showing
it. All of them fail with "Cannot access a chrome-extension:// URL of different extension". This is
Chrome platform security. Do not retry variants. Extension unlock and passkey popouts are layer 3,
or the user.

## Trusted click recipe (layer 2)

1. Scroll the button into view and read its `getBoundingClientRect()` centre.
2. Dispatch `mouseMoved` (button `none`), `mousePressed` (button `left`, `clickCount: 1`),
   `mouseReleased` at that point.
3. Start network capture **before** clicking. A completed ceremony posts an assertion to the site's
   verify endpoint. No request at all means the ceremony died in the browser (synthetic click, locked
   extension, wrong window), and selector work will not fix it.

## Diagnosing "nothing happened"

- A synthetic `el.click()` (`isTrusted: false`) never starts WebAuthn. The site shows a generic error.
- Locked Bitwarden extension: the ceremony starts and nothing answers it. Ask the user to unlock.
- A debugger attached to the tab can interfere with handing the ceremony to an extension
  authenticator. If a trusted click with an unlocked extension still produces no prompt, ask the user
  to click the passkey button once by hand, then continue.
- Never run passkey or unlock flows from cron or other headless sessions.
