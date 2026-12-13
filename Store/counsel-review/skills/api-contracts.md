---
name: api-contracts
applies: New or changed HTTP or RPC endpoints, OpenAPI/GraphQL/protobuf schemas, or generated client SDKs
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# API contracts

Find endpoints whose behaviour doesn't match what they promise: the spec, the status codes, the error shape and the conventions the rest of the API already follows. A client written from the docs should work against the code.

## Investigate

- Read each new or changed handler whole, with its route, middleware and the schema or spec entry for it (OpenAPI, GraphQL SDL, `.proto`). Grep for the route or operation name to find both.
- Compare the code with the spec: every field it returns or accepts, which are required, their types and formats, and every status code it can send. A field in one and not the other is a finding.
- Status codes: does a missing resource give 404, a bad input 400 or 422, a conflict 409, a permission failure 403, as the other endpoints do? Does a create return 201 with the new resource or its location?
- Errors: does every failure path use the API's shared error shape and helper (grep for it), or does one return a bare string or a stack trace?
- Input: is the body validated before use, with unknown fields handled the way the API's other endpoints handle them? Are limits (page size, string length, list length) enforced?
- Lists: is the endpoint paginated like the others (cursor or page, the same parameter names), with a stable order and a maximum page size?
- Retries: is a create or payment endpoint safe to retry (an idempotency key, or a natural unique key), and are `PUT`/`DELETE` idempotent?
- Generated clients and docs: if the repository generates an SDK or docs from the spec, were they regenerated in this change?

## Levels

- **Critical**: a client following the spec will fail or corrupt data: a required field the code never sends, a type that differs, a non-idempotent retryable create that can double-charge.
- **Medium**: behaviour differs from the API's own conventions in a way clients must special-case: the wrong status code, a different error shape, an unbounded list, unvalidated input.
- **Low**: the spec and code agree but the spec is unclear or incomplete: a missing description, an undocumented status code, an example that no longer matches.

## Not a finding

- Breaking an existing contract that clients already use: that belongs to breaking-changes.
- Naming preferences (`userId` vs `user_id`) when the API is already consistent with itself.
- Authorization holes: those belong to security.

## Example

```json
{
  "level": "medium",
  "title": "Missing invoice returns 500 instead of 404",
  "file": "src/routes/invoices.ts",
  "start_line": 48,
  "end_line": 52,
  "blurb": "`getInvoice` throws when the id isn't found, and the error falls through to the generic handler, so clients get a 500 with a stack trace. The OpenAPI spec and every other `GET /{id}` route answer 404 with the shared `ApiError` body.",
  "beyond_diff": "The billing SDK retries on 5xx, so a mistyped id is retried five times before failing.",
  "fix": "if (!invoice) throw new NotFound('invoice', id)",
  "fix_lang": "ts",
  "confidence": "high"
}
```
