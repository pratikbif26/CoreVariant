import pytest
from fastapi.testclient import TestClient

import api.main
from src.llm_generator import ReportError

client = TestClient(api.main.app)
BODY = {"chrom": "7", "pos": 140453136, "ref": "A", "alt": "T", "assembly": "hg19", "variant_id": "v"}
KEY = {"X-Groq-Api-Key": "secret-key"}


@pytest.fixture
def lookup(monkeypatch):
    def set_status(status):
        evidence = {"status": status, "assembly": "hg19", "classification": "Pathogenic", "submissions": []}
        monkeypatch.setattr(api.main, "fetch_variant", lambda *a: evidence)

    monkeypatch.setattr(api.main, "build_report", lambda *a: "the report")
    set_status("found")
    return set_status


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_found_returns_facts_and_report(lookup):
    body = client.post("/interpret", json=BODY, headers=KEY).json()
    assert body["report"] == "the report"
    assert "Classification: Pathogenic" in body["facts"]
    assert body["error"] is None


def test_without_a_key_there_are_facts_but_no_report(lookup):
    body = client.post("/interpret", json=BODY).json()
    assert body["report"] is None and body["facts"]


@pytest.mark.parametrize("status", ["not_found", "lookup_failed", "unsupported"])
def test_other_statuses_have_no_report(lookup, status):
    lookup(status)
    response = client.post("/interpret", json=BODY, headers=KEY)
    assert response.status_code == 200
    assert response.json()["report"] is None and response.json()["facts"] is None


def test_llm_error_is_reported_beside_the_facts(lookup, monkeypatch):
    def fail(*a):
        raise ReportError("boom")

    monkeypatch.setattr(api.main, "build_report", fail)
    body = client.post("/interpret", json=BODY, headers=KEY).json()
    assert body["error"] == "boom" and body["facts"] and body["report"] is None


@pytest.mark.parametrize("change", [{"assembly": "hg18"}, {"pos": 0}, {"pos": "x"}, {"chrom": "1 OR 2"}])
def test_bad_input_is_rejected_without_echoing_the_key(lookup, change):
    response = client.post("/interpret", json={**BODY, **change}, headers=KEY)
    assert response.status_code == 422
    assert "secret-key" not in response.text
