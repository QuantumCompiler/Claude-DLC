# Exact powers count as the larger unit

## Job
In `gguf-py/gguf/utility.py`, change `model_weight_count_rounded_notation`: an exact power should count as the larger unit (1000 gives "1.0K", 1000000 gives "1.0M", 1000000000 gives "1.0B", 10**12 gives "1.0T"), and counts under 1000 should be returned as the plain integer with no suffix (512 gives "512", 0 gives "0"). Everything else must stay exactly as it is now. Change only that file. Do not commit.

## Files
- `gguf-py/gguf/utility.py`

## Check
PYTHONPATH=gguf-py python3 -c "from gguf.utility import model_weight_count_rounded_notation as f; assert [f(1000), f(10**6), f(10**9), f(10**12), f(512), f(0), f(1500), f(7241732096)] == ['1.0K', '1.0M', '1.0B', '1.0T', '512', '0', '1.5K', '7.2B'], [f(1000), f(10**6), f(10**9), f(10**12), f(512), f(0), f(1500), f(7241732096)]"
