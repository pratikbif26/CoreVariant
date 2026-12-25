"""Runs app.py headlessly with a fake upload, lookup and LLM. No network, no real key."""
import io

import pytest
import streamlit
from streamlit.testing.v1 import AppTest

from src import api_fetcher, llm_generator

VCF = "#CHROM\tPOS\tID\tREF\tALT\n" + "".join(f"1\t{i}\tv{i}\tA\tG\n" for i in range(1, 4))
HIT = {"metadata": {"gene": "G", "classification": "Pathogenic"}, "evidence": "e"}


@pytest.fixture
def calls(monkeypatch):
    """Records the key used for each LLM call."""
    made = []
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(streamlit, "file_uploader", lambda *a, **k: io.BytesIO(VCF.encode()))
    monkeypatch.setattr(api_fetcher, "fetch_variant_from_api", lambda *a: HIT)
    monkeypatch.setattr(llm_generator, "generate_acmg_report", lambda v, d, key: made.append(key) or "report")
    return made


def run_app(secrets=None):
    at = AppTest.from_file("../app.py", default_timeout=60)
    # Never empty: an empty dict would make Streamlit read the real secrets.toml.
    at.secrets = secrets or {"UNUSED": "x"}
    return at.run()


def test_secrets_key_wins_and_hides_key_box(calls, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    at = run_app({"GROQ_API_KEY": "from-secrets"})
    assert not at.text_input
    at.button(key="btn_single").click().run()
    assert calls == ["from-secrets"]
    assert at.get("download_button")


def test_env_key_hides_key_box(calls, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    at = run_app()
    assert not at.text_input
    at.button(key="btn_single").click().run()
    assert calls == ["from-env"]


def test_no_key_shows_key_box(calls):
    at = run_app()
    assert len(at.text_input) == 1


def test_llm_error_is_an_error_without_pdf(calls, monkeypatch):
    def fail(*a):
        raise llm_generator.ReportError("boom")

    monkeypatch.setattr(llm_generator, "generate_acmg_report", fail)
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    assert any("boom" in e.value for e in at.error)
    assert not at.get("download_button")
    assert not at.exception


def test_session_limit_stops_single_requests(calls):
    at = run_app({"GROQ_API_KEY": "k"})
    at.session_state["report_requests"] = 20
    at.button(key="btn_single").click().run()
    assert calls == []
    assert any("limit" in e.value for e in at.error)
    assert not at.get("download_button")


def test_session_limit_applies_inside_a_batch(calls):
    at = run_app({"GROQ_API_KEY": "k"})
    at.session_state["report_requests"] = 19
    at.button(key="btn_batch").click().run()
    assert len(calls) == 1
    summaries = at.dataframe[-1].value["ACMG Summary"].tolist()
    assert summaries[0] == "report"
    assert all(s.startswith("not available") for s in summaries[1:])
