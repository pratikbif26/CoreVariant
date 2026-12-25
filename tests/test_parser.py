import pytest

from src.vcf_parser import MAX_BYTES, SAMPLE_VCF, VcfError, detect_build, parse_vcf

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\n"


def vcf(*rows, samples=()):
    """An inline VCF; each row is (pos, ref, alt, *genotypes)."""
    columns = ["#CHROM", "POS", "ID", "REF", "ALT"]
    if samples:
        columns += ["QUAL", "FILTER", "INFO", "FORMAT", *samples]
    lines = ["\t".join(columns)]
    for pos, ref, alt, *calls in rows:
        line = ["1", str(pos), ".", ref, alt]
        if samples:
            line += [".", ".", ".", "GT:DP", *[f"{c}:9" for c in calls]]
        lines.append("\t".join(line))
    return "\n".join(lines).encode()


def test_multi_allelic_alt_becomes_rows():
    result = parse_vcf((HEADER + "1\t100\trs1\tC\tA,G\n").encode())
    assert [v["ALT"] for v in result["variants"]] == ["A", "G"]
    assert [v["LABEL"] for v in result["variants"]] == ["rs1 C>A", "rs1 C>G"]
    assert result["variants"][0]["GENOTYPE"] == "not in file"


def test_repeated_ids_get_distinct_labels():
    result = parse_vcf((HEADER + "1\t100\trs1\tC\tA\n1\t200\trs1\tC\tA\n").encode())
    assert [v["LABEL"] for v in result["variants"]] == ["rs1 C>A", "rs1 C>A #2"]


def test_missing_id_and_crlf():
    row = parse_vcf((HEADER + "1\t100\t.\tC\tA\n").replace("\n", "\r\n").encode())["variants"][0]
    assert (row["ID"], row["ALT"]) == ("1:100", "A")


@pytest.mark.parametrize("content, words", [
    (b"", "empty"),
    (b"  \n\n", "empty"),
    (b"\xff\xfe\x00bad", "not readable text"),
    (HEADER.encode(), "no variant rows"),
    (b"hello, this is not a vcf\n", "does not look like a VCF"),
])
def test_each_unreadable_file_says_why(content, words):
    with pytest.raises(VcfError, match=words):
        parse_vcf(content)


def test_malformed_rows_are_counted_not_hidden():
    result = parse_vcf((HEADER + "1\t100\t.\tC\tA\n1 200 . C A\n").encode())
    assert result["unreadable"] == 1 and len(result["variants"]) == 1


def test_variants_the_sample_does_not_carry_are_skipped():
    content = vcf((1, "C", "A", "0/1"), (2, "C", "A", "0/0"), (3, "C", "A", "0|0"),
                  (4, "C", "A", "1|1"), (5, "C", "A", "./."), (6, "C", "A", "0/."), (7, "C", "A", "./1"),
                  samples=["S1"])
    result = parse_vcf(content)
    assert result["skipped"] == 2
    assert [(v["POS"], v["GENOTYPE"]) for v in result["variants"]] == [
        ("1", "0/1"), ("4", "1|1"), ("5", "genotype unknown"), ("6", "genotype unknown"), ("7", "./1")]


def test_only_the_carried_allele_of_a_multi_allelic_row_is_kept():
    result = parse_vcf(vcf((1, "C", "A,G", "0/2"), samples=["S1"]))
    assert [v["ALT"] for v in result["variants"]] == ["G"]
    assert result["skipped"] == 1


def test_several_samples_need_a_choice():
    content = vcf((1, "C", "A", "0/1", "0/0"), samples=["mum", "child"])
    asked = parse_vcf(content)
    assert asked["needs_sample"] and asked["samples"] == ["mum", "child"] and asked["variants"] == []
    assert len(parse_vcf(content, "mum")["variants"]) == 1
    assert parse_vcf(content, "child")["skipped"] == 1
    with pytest.raises(VcfError, match="no sample named"):
        parse_vcf(content, "dad")


def test_twenty_variants_are_accepted_and_twenty_one_are_rejected_whole():
    assert len(parse_vcf(vcf(*[(i, "C", "A") for i in range(1, 21)]))["variants"]) == 20
    with pytest.raises(VcfError, match="21 variants.*limit is 20") as error:
        parse_vcf(vcf(*[(i, "C", "A") for i in range(1, 22)]))
    assert error.value.too_large


def test_skipped_variants_do_not_count_towards_the_limit():
    rows = [(i, "C", "A", "0/0") for i in range(1, 100)] + [(100, "C", "A", "0/1")]
    assert len(parse_vcf(vcf(*rows, samples=["S1"]))["variants"]) == 1


def test_files_over_one_megabyte_are_rejected():
    with pytest.raises(VcfError, match="1 MB") as error:
        parse_vcf(b"#" * (MAX_BYTES + 1))
    assert error.value.too_large


def test_sample_data_parses_and_shows_both_genotype_cases():
    result = parse_vcf(SAMPLE_VCF.encode())
    assert result["build"] == "hg19" and result["skipped"] == 1
    assert "genotype unknown" in [v["GENOTYPE"] for v in result["variants"]]


@pytest.mark.parametrize("header, build", [
    ("##contig=<ID=1,length=248956422>", "hg38"),
    ("##contig=<ID=chr1,length=249250621>", "hg19"),
    ("##reference=file:///ref/GRCh38.fa", "hg38"),
    ("##reference=human_g1k_v37.fasta", "hg19"),
    ("##fileformat=VCFv4.2", None),
])
def test_detect_build(header, build):
    assert detect_build(header + "\n#CHROM\tPOS\n") == build
