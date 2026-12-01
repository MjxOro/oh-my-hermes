# Account signup inside a vendor's desktop app

Use when the product has no web signup: the site is a landing page plus `/download`, and
`/openapi.json` or `/llms.txt` documents installer endpoints only. The account then lives inside a
Chromium/Electron app, driven over CDP with `scripts/chromium_app_cdp.py`, not with the browser tools.

## 1. Install (macOS example)

```bash
uname -m                                    # pick the matching build
curl -sL -o ~/Downloads/App.dmg 'https://<site>/download/macos?arch=arm64' -w '%{http_code}\n'
hdiutil attach ~/Downloads/App.dmg          # mounts at /Volumes/<Product>
cp -R '/Volumes/<Product>/<Product>.app' /Applications/ && hdiutil detach '/Volumes/<Product>'
xattr -d com.apple.quarantine /Applications/<Product>.app   # else the first launch blocks on Gatekeeper
```

`file` may report the dmg as XZ data. That is the APFS image, and `hdiutil attach` still works.

## 2. Attach over CDP

Quit any running instance first (`--remote-debugging-port` is ignored while one runs), then start it
as a background process:

```bash
/Applications/<Product>.app/Contents/MacOS/<Product> --remote-debugging-port=9333
curl -s http://127.0.0.1:9333/json/version     # Browser: Chrome/<v>  => attach is live
python3 scripts/chromium_app_cdp.py list       # find the UI target
```

Electron apps often render their UI in a bundled extension page (`chrome-extension://<id>/main.html#/...`).
That page target is the one to drive (`--match main.html`).

- A websocket `403 Forbidden` ("Rejected an incoming WebSocket connection") means the Origin header
  was not suppressed. The helper already suppresses it. The other fix is starting the app with
  `--remote-allow-origins=*`.
- Screens are usually hash routes, so polling `location.href` tells you whether a click advanced the flow.

## 3. Drive the signup

1. Prefer the app's own email-code flow over a provider button. A "Sign in with Google" inside the
   app's profile has no Google session and will ask for the account password. Never type it.
2. One-time-code fields are controlled widgets. Type with CDP `Input.insertText` after focusing:
   `python3 scripts/chromium_app_cdp.py type 'input[name=code]' --from-env CODE`, with `CODE` coming
   from a script that read the mailbox, or have the user type it in the app.
3. Skip "import browser data" and "import passwords" screens (the user's privacy call). Click through
   feature tours. **Stop** at any plan, subscription or API-key choice and name the screen.
4. A `Skip` rendered as `<a>` is invisible to a `querySelectorAll('button')` scan. Match leaf text and
   click the closest `button,[role=button],a`.

## 4. Verify and leave clean

- UI text is weak proof: the app keeps its session in storage. Grep the app profile for the user id it
  wrote (macOS: `~/Library/Application Support/<Product>`).
- Quit the debug instance, relaunch normally (`open -a <Product>`), and check again that the session
  survived.
- Report the account address, the sign-in route used, and the screen onboarding stopped on.
