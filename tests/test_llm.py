import json

import pytest

from src import llm_generator
from src.plain import evidence_pack, frequency_words, submission_counts

DATA = {
    "assembly": "hg19", "hgvs": "chr13:g.100_101insA", "gene": "BRCA2", "myvariant_status": "not_found",
    "variation_id": "266902", "accession": "VCV000266902", "classification": "Pathogenic",
    "review_status": "reviewed by expert panel", "somatic_impact": None, "oncogenicity": None,
    "conflict": False, "cadd_phred": None, "revel": None,
    "submissions": [{"submitter": "lab-x", "classification": "Pathogenic"},
                    {"submitter": "lab-y", "classification": None}],
}


class FakeGroq:
    """Stands in for the Groq client so tests never touch the network."""

    def __init__(self, api_key):
        self.chat = self
        self.completions = self

    reply = json.dumps(dict.fromkeys(llm_generator.HEADINGS, "summary text"))

    def create(self, **kwargs):
        FakeGroq.model = kwargs["model"]
        FakeGroq.prompt = " ".join(m["content"] for m in kwargs["messages"])
        message = type("M", (), {"content": self.reply})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


@pytest.mark.parametrize("env, expected", [(None, "openai/gpt-oss-120b"), ("x", "x")])
def test_model_from_env(monkeypatch, env, expected):
    monkeypatch.setattr(llm_generator, "Groq", FakeGroq)
    if env:
        monkeypatch.setenv("GROQ_MODEL", env)
    else:
        monkeypatch.delenv("GROQ_MODEL", raising=False)
    assert llm_generator.build_report("v", DATA, "key").endswith("summary text")
    assert FakeGroq.model == expected


class BrokenGroq(FakeGroq):
    def create(self, **kwargs):
        raise RuntimeError("rejected key secret-key")


class EmptyGroq(FakeGroq):
    def create(self, **kwargs):
        message = type("M", (), {"content": None})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


@pytest.mark.parametrize("client, key", [(BrokenGroq, "secret-key"), (FakeGroq, "")])
def test_failures_raise_without_leaking_the_key(monkeypatch, client, key):
    monkeypatch.setattr(llm_generator, "Groq", client)
    with pytest.raises(llm_generator.ReportError) as error:
        llm_generator.build_report("v", DATA, key)
    assert "secret-key" not in str(error.value)


def test_an_empty_answer_shows_no_summary(monkeypatch):
    monkeypatch.setattr(llm_generator, "Groq", EmptyGroq)
    with pytest.raises(llm_generator.SummaryWithheld):
        llm_generator.build_report("v", DATA, "k")


def report_with(monkeypatch, text, data=DATA):
    """A report where the model puts `text` in its first section."""
    monkeypatch.setattr(llm_generator, "Groq", FakeGroq)
    reply = {**dict.fromkeys(llm_generator.HEADINGS, "Fine."), "in_short": text}
    monkeypatch.setattr(FakeGroq, "reply", json.dumps(reply))
    return llm_generator.build_report("v", data, "key")


def test_missing_values_are_never_called_absent():
    facts = llm_generator.format_facts("v", DATA)
    assert "gnomAD genome allele frequency: not available (no MyVariant.info record under chr13:g.100_101insA)" in facts
    assert "Clinical impact: not available" in facts
    assert "absent" not in facts.lower() and "rare" not in facts.lower()
    failed = llm_generator.format_facts("v", {**DATA, "myvariant_status": "failed"})
    assert "gnomAD genome allele frequency: not available (lookup failed)" in failed
    no_clinvar = llm_generator.format_facts("v", {**DATA, "classification": None, "accession": None})
    assert "Classification: not available" in no_clinvar


def test_prompt_asks_for_no_extras(monkeypatch):
    report_with(monkeypatch, "ok")
    for word in ("therap", "literature", "citation", "PVS1", "ACMG", "lab-x"):
        assert word.lower() not in FakeGroq.prompt.lower()


@pytest.mark.parametrize("text", [
    "This variant is benign.",
    "It is likely pathogenic.",
    "It is absent from gnomAD.",
    "This is a rare variant.",
    "See RCV000999999.",
    "It is listed as VCV000266902.",
    "PMID 12345 reports it.",
    "Meets PVS1.",
    "Its CADD score is 32.",
    "Seven labs agree.",
    "Patients should be treated.",
    "The labs disagree because they used old data.",
    "The change hyperactivates the protein.",
    "It is observed only occasionally.",
])
def test_untraceable_summary_is_withheld(monkeypatch, text):
    with pytest.raises(llm_generator.SummaryWithheld):
        report_with(monkeypatch, text)


def test_a_bad_first_answer_is_retried_once(monkeypatch):
    replies = [json.dumps(dict.fromkeys(llm_generator.HEADINGS, "It is benign.")),
               json.dumps(dict.fromkeys(llm_generator.HEADINGS, "Second try."))]

    class Twice(FakeGroq):
        def create(self, **kwargs):
            message = type("M", (), {"content": replies.pop(0)})
            return type("R", (), {"choices": [type("C", (), {"message": message})]})

    monkeypatch.setattr(llm_generator, "Groq", Twice)
    assert "Second try." in llm_generator.build_report("v", DATA, "key")
    assert replies == []


def test_traceable_summary_is_kept_under_its_headings(monkeypatch):
    text = "ClinVar lists this BRCA2 change as Pathogenic."
    report = report_with(monkeypatch, text)
    assert f"### In short\n{text}" in report
    for heading in llm_generator.HEADINGS.values():
        assert f"### {heading}\n" in report


def test_fancy_dashes_and_spaces_become_plain(monkeypatch):
    assert "expert-panel reviewed" in report_with(monkeypatch, "expert\u2011panel\u202freviewed")


def test_frequency_is_put_into_words():
    assert frequency_words("3.97994e-06") == "about 1 in 251,000 alleles"
    assert frequency_words(None) is None


def test_the_model_gets_no_accessions_or_long_decimals():
    pack = json.dumps(evidence_pack({**DATA, "gnomad_exome_af": 3.97994e-06, "revel": 0.931}))
    assert "VCV" not in pack and "3.97994" not in pack and "0.931" not in pack
    assert "about 1 in 251,000 alleles" in pack


def test_submission_totals_are_explained_from_clinvar_flags():
    subs = [{"kind": "germline", "contributes": True}] * 6 + [{"kind": "somatic", "contributes": True}] * 2
    subs += [{"kind": "germline", "contributes": False}]
    assert submission_counts(subs) == (
        "ClinVar holds 9 submissions for this variant: 6 count towards the inherited (germline) classification "
        "and 2 towards the tumour classifications. ClinVar marks the other 1 as not counting, so its breakdown "
        "is smaller than the total.")


def test_one_submission_reads_as_one():
    assert submission_counts([{"kind": "germline", "contributes": True}]) == (
        "ClinVar holds 1 submission for this variant: 1 counts towards the inherited (germline) classification.")


def test_a_frequency_must_say_alleles(monkeypatch):
    data = {**DATA, "gnomad_exome_af": 3.97994e-06}
    with pytest.raises(llm_generator.SummaryWithheld):
        report_with(monkeypatch, "Seen in about 1 in 251,000 genomes.", data)
    assert report_with(monkeypatch, "Seen in about 1 in 251,000 alleles.", data)
