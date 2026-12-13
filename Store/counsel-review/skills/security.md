---
name: security
applies: Code handling input, auth, permissions, secrets, crypto, files, shell, SQL or network calls
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Security

Find ways an attacker, or simply an unauthorised user, could read, change or break something they shouldn't.

## Investigate

- Trace every piece of outside input the change touches (request bodies, headers, query strings, files, environment, messages from other services) to where it is used. Is it validated, escaped or parameterised at that point?
- Injection: string-built SQL, shell commands, file paths, HTML, regular expressions, templates, deserialisation of untrusted data.
- Authentication and authorisation: a route or handler that can be reached without the check, a check that trusts a client-supplied ID, an ownership check missing on update/delete, a role check that fails open.
- Secrets: keys, tokens or passwords in code, logs, error messages or test fixtures; secrets sent to the client.
- Unsafe defaults: debug on, CORS `*`, TLS verification off, permissive file modes, cookies without `Secure`/`HttpOnly`.
- Crypto: home-made crypto, weak hashes for passwords, predictable randomness for tokens, comparisons that leak timing.
- Follow the changed middleware, guards and helpers to everything that uses them (grep): a weakened guard is as serious as the routes behind it.

## Levels

- **Critical** — exploitable as written: auth bypass, injection reachable from input, a secret committed, data exposed across users.
- **Medium** — exploitable under plausible conditions, or a defence that is missing where the codebase normally has one.
- **Low** — hardening: a safer default or an extra check where no exploit path is evident.

## Not a finding

- Generic advice ("consider rate limiting") with no concrete path in this change.
- Input that is already validated upstream — check before reporting, and say where if unsure.
- Test-only code using fake secrets clearly marked as such.

## Example

```json
{
  "level": "critical",
  "title": "Token check skipped when the Authorization header is missing",
  "file": "src/api/auth/middleware.ts",
  "start_line": 42,
  "end_line": 47,
  "blurb": "If a request doesn't send an `Authorization` header at all, the check is skipped and the request goes straight through. `decodeToken(undefined)` returns `null` rather than throwing, so the handler runs with `req.user = null`.",
  "beyond_diff": "`requireAuth` protects 14 routes, including `DELETE /api/projects/:id` (`src/api/routes/projects.ts:88`). No test sends a request without the header.",
  "fix": "if (!header || !verifyToken(header)) {\n  return res.status(401).json({ error: \"unauthorized\" });\n}",
  "fix_lang": "ts",
  "confidence": "high"
}
```
