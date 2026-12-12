# The {{LAYER}} tests

**Mirror.** `{{TESTS_ROOT}}/{{LAYER_DIR}}/<module>/` tests `{{SOURCE_ROOT}}/{{LAYER_DIR}}/<module>/` ([ADR 0004]({{DOCS_FROM_CARD}}/adrs/{{APP}}/tests-mirror-architecture.md)); a new module brings its test directory in the same change.

**Builds as:** {{TEST_UNIT}}, depending on {{THIS_LAYER_AND_BELOW}}: a test that imports above this layer fails the layering check. A behavior spanning layers is tested in the highest layer it touches.

**Support:** {{SHARED_FIXTURES_AT_THIS_LAYER}}
<!-- guide: the shared fakes and fixtures, each living at the lowest layer that needs it. "None yet" is fine. Delete this comment. -->

**Conventions:** hermetic — no network, nothing written outside the test's own temporary directory (named with a random draw where tests run in parallel), never the real user state ({{HOME_GUARD}}); {{REAL_RESOURCE_RULE}}.

**Depth:** [ADR 0004]({{DOCS_FROM_CARD}}/adrs/{{APP}}/tests-mirror-architecture.md) · [ADR 0001]({{DOCS_FROM_CARD}}/adrs/{{APP}}/layer-enforcement.md) · [DEVELOPER.md]({{DOCS_FROM_CARD}}/assistant/{{APP}}/DEVELOPER.md) (the test table).
