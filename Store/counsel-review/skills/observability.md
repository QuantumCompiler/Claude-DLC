---
name: observability
applies: Code that logs, emits metrics or traces, handles failures in services and jobs, or adds a new service path
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# Observability

Find changes that would leave the people on call blind: a failure nobody can see, a log nobody can search, a metric that lies, or personal data written where it shouldn't be.

## Investigate

- Find how the project logs, counts and traces (grep for its logger, metrics client and tracer) and read one existing, well-instrumented path as the model.
- Failure paths: when the new code catches an error, retries, falls back or gives up, does it log or count it, with enough context (ids, not payloads) to find the request? A swallowed error with no trace is a finding.
- Levels: is `error` kept for things that need a person? Is something that happens on every request logged at `info` or higher in a hot path?
- Structure: does the change use the project's structured fields (`logger.info("msg", {orderId})`) or does it format values into the message where they can't be searched?
- Personal and secret data: does a log line, metric label or span attribute include a token, password, email, full request body, card number or address?
- Metrics: is a new metric's name and unit consistent with the others? Is a label unbounded (user id, URL with ids, free text), which multiplies its cost?
- Traces: does new outbound work (HTTP, queue, database) run inside the current span or start a child, so the trace isn't broken?
- Background jobs and new services: is there a signal that they ran, and that they failed?

## Levels

- **Critical**: secrets or personal data written to logs, metrics or traces; or a failure on a money, data-loss or security path that leaves no trace at all.
- **Medium**: an error swallowed or logged without the context needed to find it; an unbounded metric label; noisy logging in a hot path; a broken trace.
- **Low**: inconsistent names, levels or units; a message that could say more with an id.

## Not a finding

- Missing instrumentation in code the change didn't touch.
- Wanting more metrics where the existing ones already show the failure.
- How the error itself is handled (retries, fallbacks): that belongs to error-handling.

## Example

```json
{
  "level": "critical",
  "title": "Password reset tokens written to the info log",
  "file": "src/auth/reset.py",
  "start_line": 31,
  "end_line": 31,
  "blurb": "`logger.info(f\"reset link sent: {link}\")` logs the full reset link, token included, at info level. Anyone who can read the logs can reset any account whose link is still valid.",
  "beyond_diff": "The info log is shipped to the shared log platform, which the whole engineering org can search.",
  "fix": "logger.info(\"reset link sent\", extra={\"user_id\": user.id})",
  "fix_lang": "py",
  "confidence": "high"
}
```
