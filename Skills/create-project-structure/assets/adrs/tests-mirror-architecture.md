# ADR 0004 — Tests live in the layer of what they test

**Status:** Accepted · **Date:** {{DATE}}

## Context

A test tree with its own geography answers "where is this tested?" with a search instead of a path, and a test that reaches across layers freely is an undeclared dependency.

## Decision

**The test tree follows the architecture, and a test is written in the layer of the thing it tests.**

- `{{TESTS_ROOT}}/<layer>/<module>/` mirrors `{{SOURCE_ROOT}}/<layer>/<module>/`; a new module brings its test directory in the same change.
- A test obeys the same dependency law as its subject: a Data test does not reach into Business for its fixtures.
- A behavior spanning layers is tested **in the highest layer involved**.
- Shared fixtures and fakes sink like shared code: they live at the lowest layer that needs them.
- Tests are hermetic: no network, no real user state, nothing written outside the test's own temporary directory.

## Consequences

- The test tree is a map of coverage: an empty `tests/<layer>/<module>/` is a visible hole.
- Moving a module moves its tests in the same change.
- A test that cannot be written without an upward dependency is exposing a design fault in its subject.

## Enforcement

{{LAYER_CONTEXT_CHECK}} checks the mirrored shape; {{LAYERING_CHECK}} applies the dependency law to the tests exactly as to the source.
