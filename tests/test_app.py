"""Runs app.py headlessly with a fake upload, lookup and LLM. No network, no real key."""
import io

import pytest
import requests
import streamlit
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

import api.main
from src import llm_generator

VCF = "#CHROM\tPOS\tID\tREF\tALT\n" + "".join(f"1\t{i}\tv{i}\tA\tG\n" for i in range(1, 4))
HIT = {
    "status": "found", "message": "", "gene": "G", "classification": "Pathogenic",
    "review_status": "reviewed by expert panel", "conflict": False,
    "submissions": [{"accession": "SCV1", "submitter": "lab", "classification": None, "review_status": None}],
}


@pytest.fixture
def calls(monkeypatch):
    """Records the key used for each LLM call."""
    made = []
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("API_URL", raising=False)
    client = TestClient(api.main.app)

    def post(url, json, headers, timeout):
        return client.post(url.removeprefix("http://localhost:8000"), json=json, headers=headers)

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(streamlit, "file_uploader", lambda *a, **k: io.BytesIO(VCF.encode()))
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: HIT)
    monkeypatch.setattr(api.main, "build_report", lambda v, d, key: made.append(key) or "report")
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

    monkeypatch.setattr(api.main, "build_report", fail)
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
    summaries = at.dataframe[-1].value["Summary"].tolist()
    assert summaries[0] == "report"
    assert all(s.startswith("not available") for s in summaries[1:])


@pytest.mark.parametrize("status", ["not_found", "lookup_failed", "unsupported"])
def test_only_found_variants_reach_the_llm(calls, monkeypatch, status):
    miss = {**HIT, "status": status, "classification": None, "gene": None, "message": f"reason: {status}"}
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: miss)
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    shown = [m.value for m in [*at.error, *at.warning]]
    assert any(status in message for message in shown)
    at.button(key="btn_batch").click().run()
    table = at.dataframe[-1].value
    assert table["Status"].tolist() == [status.replace("_", " ")] * 3
    assert table["Germline classification"].tolist() == ["not available"] * 3
    assert calls == []


def test_conflict_is_warned(calls, monkeypatch):
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: {**HIT, "conflict": True})
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    assert any("disagree" in w.value for w in at.warning)


def test_selected_build_is_used_and_header_mismatch_warned(calls, monkeypatch):
    used = []
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: used.append(a[-1]) or HIT)
    vcf = "##reference=GRCh38\n" + VCF
    monkeypatch.setattr(streamlit, "file_uploader", lambda *a, **k: io.BytesIO(vcf.encode()))
    at = run_app({"GROQ_API_KEY": "k"})
    assert any("hg38" in w.value for w in at.warning)
    at.selectbox(key="assembly").select("hg38").run()
    assert not at.warning
    at.button(key="btn_single").click().run()
    assert used == ["hg38"]


def test_pdf_header_survives_non_latin_ids():
    from src.pdf_exporter import generate_pdf_bytes

    assert generate_pdf_bytes("text", "rs\u03b2", "G", "Pathogenic").startswith(b"%PDF")


def test_somatic_is_shown_and_facts_survive_an_llm_error(calls, monkeypatch):
    def fail(*a):
        raise llm_generator.ReportError("boom")

    monkeypatch.setattr(api.main, "build_report", fail)
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: {**HIT, "somatic_impact": "Tier I - Strong"})
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    assert any("Tier I - Strong" in m.value for m in at.markdown)
    assert not at.get("download_button")
    at.button(key="btn_batch").click().run()
    assert at.dataframe[-1].value["Somatic clinical impact"].tolist() == ["Tier I - Strong"] * 3


def test_unreachable_api_is_lookup_failed(calls, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(requests, "post", down)
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    assert any("Lookup failed" in e.value for e in at.error)
    at.button(key="btn_batch").click().run()
    assert at.dataframe[-1].value["Status"].tolist() == ["lookup failed"] * 3


def test_position_the_api_rejects_is_unsupported(calls, monkeypatch):
    vcf = VCF.replace("1\t1\t", "1\t0\t")
    monkeypatch.setattr(streamlit, "file_uploader", lambda *a, **k: io.BytesIO(vcf.encode()))
    at = run_app({"GROQ_API_KEY": "k"})
    at.button(key="btn_single").click().run()
    assert any("rejected" in w.value for w in at.warning)


def test_app_says_research_use_only(calls):
    at = run_app()
    assert any("Research use only" in c.value for c in at.caption)
