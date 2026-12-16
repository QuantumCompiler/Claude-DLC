---
name: counsel-review-api-stays
applies: Any change to counsel-review's app, page server or mod
when: ["Plugins/foundry/app/**", "Plugins/foundry/scripts/page_server.py", "Plugins/foundry/hooks/**", "Plugins/foundry/assets/**"]
---
# counsel-review: the API and behaviour do not change

## Rules
- Every `/api/*` and `/mod/*` route of `scripts/page_server.py` keeps its path, method, parameters, answer shape, token rule and errors. The app calls them exactly as `assets/app.html` does (`X-Token` from the page's token, JSON bodies, a JSON `{error}` shown as the message).
- The Host check, the token check, phone mode with its sign-in, `__TOKEN__`, `__BUILD__` and `__PHONE__` replacements, idle exit and `Cache-Control: no-store` stay as they are.
- Every behaviour and every piece of text of the old page survives in the view that replaces it: buttons, explanations, empty states, polling, keyboard use, confirmations, hash routes the mod or skills open.
- The plugin is Foundry (`Plugins/foundry`, commands `/foundry:create|info|run`); the MCP server name stays, and the name people read for the review side is "Counsel Review".
- Every existing test keeps passing; a test that read the old page is pointed at what replaces it, not deleted.

## Files
- Plugins/foundry/tests/test_page_server.py

## Review
- List any route, call, poll, behaviour or text of `assets/app.html` for the moved view that has no counterpart in `app/src/`.
