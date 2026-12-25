import pytest

from src import llm_generator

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

    reply = "summary text"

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


@pytest.mark.parametrize("client, key", [(BrokenGroq, "secret-key"), (EmptyGroq, "k"), (FakeGroq, "")])
def test_failures_raise_without_leaking_the_key(monkeypatch, client, key):
    monkeypatch.setattr(llm_generator, "Groq", client)
    with pytest.raises(llm_generator.ReportError) as error:
        llm_generator.build_report("v", DATA, key)
    assert "secret-key" not in str(error.value)


def report_with(monkeypatch, reply):
    monkeypatch.setattr(llm_generator, "Groq", FakeGroq)
    monkeypatch.setattr(FakeGroq, "reply", reply)
    return llm_generator.build_report("v", DATA, "key")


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


@pytest.mark.parametrize("reply", [
    "This variant is benign.",
    "It is likely pathogenic.",
    "It is absent from gnomAD.",
    "This is a rare variant.",
    "See RCV000999999.",
    "PMID 12345 reports it.",
    "Meets PVS1.",
    "Its CADD score is 32.",
])
def test_untraceable_summary_is_withheld(monkeypatch, reply):
    report = report_with(monkeypatch, reply)
    assert reply not in report
    assert "Summary withheld" in report
    assert "## ClinVar germline classification" in report


def test_traceable_summary_is_kept(monkeypatch):
    reply = "ClinVar lists VCV000266902 as Pathogenic in BRCA2 (hg19); frequency is not available."
    assert reply in report_with(monkeypatch, reply)


def test_fancy_dashes_and_spaces_become_plain(monkeypatch):
    assert "expert-panel reviewed" in report_with(monkeypatch, "expert\u2011panel\u202freviewed")
