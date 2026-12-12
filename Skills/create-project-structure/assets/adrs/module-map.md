# ADR 0002 — The module map is the layer law's one declaration

**Status:** Accepted · **Date:** {{DATE}}

## Context

[ADR 0001](layer-enforcement.md) fixes the layers and the rule between them. A law stated in prose and again in the build drifts the first time one of them changes; the build and every check must read one declaration.

## Decision

**`{{MODULE_MAP_PATH}}` is the one declaration of which module sits in which layer and which modules it may depend on, and this table restates it.** A module depends only on modules in its own layer or any layer below; which ones, within that bound, is the map's row.

| Layer | Modules | May depend on |
|---|---|---|
| Presentation | {{PRESENTATION_MODULES}} | Presentation, Business, Data, Infrastructure |
| Business | {{BUSINESS_MODULES}} | Business, Data, Infrastructure |
| Data | {{DATA_MODULES}} | Data, Infrastructure |
| Infrastructure | {{INFRASTRUCTURE_MODULES}} | Infrastructure |

## Consequences

- A new module is a row in the map, a name in this table and on its layer card, and a test directory — in the same change; any one alone fails the check below.
- A module moving layers is a new record superseding this one; the table is history at the date it holds.

## Enforcement

{{LAYER_CONTEXT_CHECK}} holds this table, the layer cards' Modules lines and the mirrored test tree equal to the map; {{LAYERING_CHECK}} holds the code to the map.
