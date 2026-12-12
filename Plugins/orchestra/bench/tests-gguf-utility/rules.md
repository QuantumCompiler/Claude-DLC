# Write tests for existing code

## Job
Write pytest tests for the existing Python module given as the source (`gguf-py/gguf/utility.py` in llama.cpp). Do not change the source. Put all tests in the one file given as the target. The tests import the module as `from gguf.utility import ...` (the check puts `gguf-py` on `PYTHONPATH`).

## Inventory
Every public function and class with its signature, and for each function every branch and its result: the rounding and suffix rules of `model_weight_count_rounded_notation`, how `size_label` combines expert counts, every part `naming_convention` adds and in what order, and the file format `SafetensorsLocal` expects (header length, JSON header, offsets). Say which parts need the network (`SafetensorRemote`).

## Draft
- pytest, standard library and numpy only; no network: do not test `SafetensorRemote` beyond what needs no request.
- Expected values must come from the inventory's description of the code, written as literal values in the tests, never computed by calling the function under test.
- Cover each branch listed in the inventory. For `SafetensorsLocal`, build a small safetensors file in `tmp_path` by hand (8-byte little-endian header length, JSON header, raw data).

## Review
That each expected value is what the source really returns (spot-check against the source), that every branch in the inventory has a test, that nothing touches the network, and that no test merely restates the implementation.

## Check
```
PYTHONPATH=gguf-py pytest -q -p no:cacheprovider {target}
```

## Open questions
- none
