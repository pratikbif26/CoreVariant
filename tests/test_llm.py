import pytest

from src import llm_generator

DATA = {"gene": "BRAF", "classification": "Pathogenic", "cadd_phred": None, "submissions": [{"submitter": "lab-x"}]}


class FakeGroq:
    """Stands in for the Groq client so tests never touch the network."""

    def __init__(self, api_key):
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        FakeGroq.model = kwargs["model"]
        FakeGroq.prompt = kwargs["messages"][-1]["content"]
        message = type("M", (), {"content": "report"})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


@pytest.mark.parametrize("env, expected", [(None, "openai/gpt-oss-120b"), ("x", "x")])
def test_model_from_env(monkeypatch, env, expected):
    monkeypatch.setattr(llm_generator, "Groq", FakeGroq)
    if env:
        monkeypatch.setenv("GROQ_MODEL", env)
    else:
        monkeypatch.delenv("GROQ_MODEL", raising=False)
    assert llm_generator.generate_acmg_report("v", DATA, "key") == "report"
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
        llm_generator.generate_acmg_report("v", DATA, key)
    assert "secret-key" not in str(error.value)


def test_prompt_marks_missing_values_and_leaves_out_submissions(monkeypatch):
    monkeypatch.setattr(llm_generator, "Groq", FakeGroq)
    llm_generator.generate_acmg_report("v", DATA, "key")
    assert "cadd_phred: not available" in FakeGroq.prompt
    assert "lab-x" not in FakeGroq.prompt
