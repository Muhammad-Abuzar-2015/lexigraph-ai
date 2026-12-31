from evaluation.smoke_benchmark import prf


def test_prf_basic():
    r = prf({"a", "b"}, {"b", "c"})
    assert r["tp"] == 1 and r["precision"] == 0.5 and r["recall"] == 0.5 and r["f1"] == 0.5


def test_prf_empty_is_zero_not_error():
    assert prf(set(), {"a"})["f1"] == 0.0
    assert prf(set(), set())["f1"] == 0.0
