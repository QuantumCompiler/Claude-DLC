from gguf.utility import model_weight_count_rounded_notation as n, size_label


def test_exact_powers():
    assert [n(1000), n(10**6), n(10**9), n(10**12)] == ["1.0K", "1.0M", "1.0B", "1.0T"]


def test_under_thousand():
    assert [n(512), n(999), n(0)] == ["512", "999", "0"]


def test_unchanged():
    assert [n(7_241_732_096), n(135_000_000), n(1_500), n(2_500_000_000_000)] == ["7.2B", "135M", "1.5K", "2.5T"]
    assert n(7_241_732_096, min_digits=3) == "7.24B"


def test_size_label():
    assert size_label(0, 6_000_000_000, 1_000_000_000, 8) == "8x7.0B"
