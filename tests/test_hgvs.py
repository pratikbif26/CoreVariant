import pytest

from src.api_fetcher import hgvs_id, normalize


@pytest.mark.parametrize("args, expected", [
    (("7", 140453136, "A", "T"), "chr7:g.140453136A>T"),
    (("chr7", 117199644, "atct", "a"), "chr7:g.117199645_117199647del"),
    (("1", 100, "AT", "A"), "chr1:g.101del"),
    (("13", 100, "C", "CA"), "chr13:g.100_101insA"),
    (("13", 32915328, "TA", "CTT"), "chr13:g.32915328_32915329delinsCTT"),
    (("1", 100, "A", "CG"), "chr1:g.100delinsCG"),
    (("chrM", 100, "A", "G"), "chrMT:g.100A>G"),
    (("MT", 100, "A", "G"), "chrMT:g.100A>G"),
    ((" 17 ", "100", "A", "G"), "chr17:g.100A>G"),
])
def test_hgvs_id(args, expected):
    assert hgvs_id(*args) == expected


@pytest.mark.parametrize("alt", ["<DEL>", "*", ".", "A[1:5[", "", "A,G"])
def test_non_sequence_alleles_are_rejected(alt):
    with pytest.raises(ValueError):
        hgvs_id("1", 100, "A", alt)


def test_ref_equal_to_alt_is_rejected():
    with pytest.raises(ValueError):
        hgvs_id("1", 100, "a", "A")


def test_normalize_trims_shared_bases():
    assert normalize(10, "CAG", "CTG") == (11, "A", "T")
