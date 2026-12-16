---
name: orchestra-api-stays
applies: Any change to Orchestra's app, page server or mod
when: ["Plugins/orchestra/app/src/**", "Plugins/orchestra/scripts/page_server.py", "Plugins/orchestra/scripts/orchestra_core/views.py", "Plugins/orchestra/scripts/orchestra_core/settings.py", "Plugins/orchestra/hooks/**", "Plugins/orchestra/src/**"]
---
# Orchestra: the API and the app's behaviour do not change unless the job says so

## Rules
- Every `/api/*` route of `scripts/page_server.py` (`home`, `runs`, `run`, `costs`, `measurements`, `activity`, `settings` GET and POST, `ping`) keeps its path, method, parameters, answer shape and errors. A new field may be added; none is renamed or removed unless the job asks for it.
- The token rule (`X-Token`, `__TOKEN__` in the page), the Host check, phone mode with its sign-in and read-only settings, `/assets/<name>` (one plain file name, known types only, no token), the page's security policy (no `'unsafe-inline'` in `script-src`), idle exit and `Cache-Control: no-store` stay as they are.
- The app calls the API only through `app/src/api.ts` (`get`, `post`): `X-Token` from the meta tag, JSON bodies, a JSON `{error}` shown as the message.
- The hash routes stay: `#/`, `#/runs`, `#/runs/<session>/<run>`, `#/costs`, `#/measurements`, `#/activity`, `#/settings`; unknown hashes show home. The mod opens `#/settings` and `#/runs`.
- The settings view keeps its scopes, each setting's description, source and current value, saving one scope at a time, removing a scope's value, the error a refused value returns, and read only in phone mode. The page pings `/api/ping` every 30 seconds and says when the server is not answering.

## Files
- Plugins/orchestra/tests/test_page_server.py

## Review
- List any route, call, poll, behaviour or text that changed without the job asking for it.
