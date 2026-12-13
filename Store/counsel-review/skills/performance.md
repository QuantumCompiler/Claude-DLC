---
name: performance
applies: Loops over data, database queries, hot paths, caching, large allocations
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Performance

Find changes that will make something noticeably slower or heavier under real data sizes and load.

## Investigate

- Queries in loops (N+1): a database call, HTTP request or file read inside a loop over records. Check the ORM: lazy relations accessed in a loop are queries too.
- Complexity on real sizes: nested loops over collections that grow, `list.contains` inside a loop, repeated sorting, re-parsing or re-compiling inside a loop.
- Hot paths: is the changed code called per request, per row, per frame, per keystroke? Follow callers to find out before judging.
- Unbounded growth: caches without eviction, lists that accumulate forever, reading a whole file or table into memory, missing pagination.
- Needless work: recomputing what could be computed once, fetching columns or rows that are thrown away, synchronous work that blocks a UI or event loop.
- Indexes: new query filters or sorts on columns without an index (check migrations and schema).

## Levels

- **Critical** — will time out, exhaust memory, or take down a service at current data sizes.
- **Medium** — a clear slowdown on a hot path or as data grows (N+1 on a list endpoint).
- **Low** — measurable but minor waste.

## Not a finding

- Micro-optimisations with no measurable effect.
- Code on cold paths (startup, admin scripts, one-off migrations) unless it is catastrophically slow.

## Example

```json
{
  "level": "medium",
  "title": "One query per order when listing orders",
  "file": "src/orders/views.py",
  "start_line": 40,
  "end_line": 42,
  "blurb": "`order.customer.name` inside the loop triggers a separate query for every order, so a page of 100 orders makes 101 queries.",
  "beyond_diff": "The list endpoint backs the dashboard's main table (`frontend/src/pages/Orders.tsx`), loaded on every visit.",
  "fix": "orders = Order.objects.select_related(\"customer\").filter(...)",
  "fix_lang": "python",
  "confidence": "high"
}
```
