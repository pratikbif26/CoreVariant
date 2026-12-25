import io

import pytest

from src.vcf_parser import detect_build, parse_uploaded_vcf

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\n"


def parse(text):
    return parse_uploaded_vcf(io.BytesIO(text.encode() if isinstance(text, str) else text))


def test_multi_allelic_alt_becomes_rows():
    df = parse(HEADER + "1\t100\trs1\tC\tA,G\n")
    assert df["ALT"].tolist() == ["A", "G"]
    assert df["LABEL"].tolist() == ["rs1 C>A", "rs1 C>G"]


def test_repeated_ids_get_distinct_labels():
    df = parse(HEADER + "1\t100\trs1\tC\tA\n1\t200\trs1\tC\tA\n")
    assert df["LABEL"].tolist() == ["rs1 C>A", "rs1 C>A #2"]


def test_missing_id_and_crlf():
    df = parse((HEADER + "1\t100\t.\tC\tA\n").replace("\n", "\r\n"))
    assert df.iloc[0].tolist() == ["1", "100", "1:100", "C", "A", "1:100 C>A"]


@pytest.mark.parametrize("content", [b"\xff\xfe\x00bad", HEADER, "", "not a vcf"])
def test_unreadable_input_gives_empty_frame(content):
    assert parse(content).empty


@pytest.mark.parametrize("header, build", [
    ("##contig=<ID=1,length=248956422>", "hg38"),
    ("##contig=<ID=chr1,length=249250621>", "hg19"),
    ("##reference=file:///ref/GRCh38.fa", "hg38"),
    ("##reference=human_g1k_v37.fasta", "hg19"),
    ("##fileformat=VCFv4.2", None),
])
def test_detect_build(header, build):
    assert detect_build(header + "\n#CHROM\tPOS\n") == build
