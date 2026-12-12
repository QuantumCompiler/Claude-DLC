# Port a C++ module to Python

## Job
Port the C++ module given as the source (llama.cpp's partial-regex matcher, `common/regex-partial.cpp` with its header `common/regex-partial.h`) to one Python 3.11 module at the target, using only the standard library (`re`, `enum`). Keep the behaviour exactly, including error cases. Then write pytest tests for it next to it, in `test_regex_partial.py` in the target's folder.

The Python module must offer exactly this interface:
- `class MatchType(enum.Enum)` with members `NONE`, `PARTIAL`, `FULL`.
- `class RegexMatch` with attributes `type` (a `MatchType`, default `NONE`) and `groups` (a list of `(begin, end)` tuples, default empty), compared by value (`==`).
- `def regex_to_reversed_partial_regex(pattern: str) -> str`, returning the same string as the C++ function, and raising `ValueError` (with the C++ message) where the C++ code throws.
- `class CommonRegex` with `__init__(self, pattern: str)` and `search(self, input: str, pos: int = 0, as_match: bool = False) -> RegexMatch`, behaving like `common_regex::search`: a full match gives `FULL` with one `(begin, end)` per group (group 0 first); a group that did not take part reports `(len(input), len(input))`, as `std::regex` does here; otherwise a partial match at the end of the input gives `PARTIAL` with one group `(begin, len(input))`; otherwise `NONE` with no groups. `pos > len(input)` raises `ValueError("Position out of bounds")`.

## Inventory
Every function, type and constant in the header and the source, with signatures. For `regex_to_reversed_partial_regex`, every branch of the pattern walk (character classes, quantifiers including `*?`, `{m,n}` repetitions, groups, alternation, escapes) and how the result is assembled, with each error message. For `common_regex::search`, the full-match path, the reversed partial-match path and the `as_match` rule. List the examples in the source's comments exactly.

## Draft
- Python 3.11, standard library only. No other files.
- Mirror the C++ structure where it helps fidelity (one walk over the pattern, a nested `process` for groups).
- Tests: cover each example in the inventory, each error case, and partial and full matches with group spans.

## Review
That every behaviour in the inventory is ported exactly (byte-for-byte equal reversed patterns, the same spans), the error cases raise `ValueError` with the C++ messages, unmatched groups report `(len(input), len(input))`, and the tests check real expected values rather than whatever the code returns.

## Check
```
pytest -q -p no:cacheprovider port
```

## Open questions
- `std::regex` (ECMAScript) and Python `re` differ in places; say where it matters for the patterns this module produces.
