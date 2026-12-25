"""Lookup tests replaying saved, trimmed NCBI and MyVariant.info responses. No network."""
import json
from pathlib import Path

import pytest
import requests

from src import clinvar
from src.api_fetcher import fetch_variant

FIXTURES = Path(__file__).parent / "fixtures"


class Saved:
    def __init__(self, status, text):
        self.status_code, self.text, self.content = status, text, text.encode()

    def json(self):
        return json.loads(self.text)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(clinvar.time, "sleep", lambda seconds: None)


@pytest.fixture
def replay(monkeypatch):
    """Serves one saved case and returns (arguments, result)."""
    def run(name):
        case = json.loads((FIXTURES / f"{name}.json").read_text())
        saved = case["responses"]

        def post(url, data, timeout):
            return Saved(*saved[url.rsplit("/", 1)[1] + " " + (data.get("term") or data["id"])])

        def get(url, params, timeout):
            return Saved(*saved[url + " " + params["assembly"]])

        monkeypatch.setattr(requests, "post", post)
        monkeypatch.setattr(requests, "get", get)
        return fetch_variant(*case["args"])

    return run


@pytest.mark.parametrize("name, variation_id, classification", [
    ("braf_hg19", "13961", "Conflicting classifications of pathogenicity"),
    ("braf_hg38", "13961", "Conflicting classifications of pathogenicity"),
    ("cftr_del", "7105", "Pathogenic"),
    ("brca1_del", "17662", "Pathogenic"),
    ("brca2_dup", "266902", "Pathogenic"),
    ("brca2_delins", "231244", "Pathogenic"),
])
def test_each_variant_type(replay, name, variation_id, classification):
    result = replay(name)
    assert result["status"] == "found"
    assert result["variation_id"] == variation_id
    assert result["classification"] == classification


def test_review_status_and_frequency(replay):
    result = replay("brca1_del")
    assert result["review_status"] == "reviewed by expert panel"
    assert result["gnomad_genome_af"] == pytest.approx(3.18552e-05)
    assert result["cadd_phred"] is None


def test_conflicting_record_shows_all_submissions(replay):
    result = replay("conflict")
    assert result["conflict"] is True
    assert len({s["classification"] for s in result["submissions"]}) > 1


def test_not_found_is_not_a_classification(replay):
    result = replay("miss")
    assert result["status"] == "not_found"
    assert result["classification"] is None
    assert "Uncertain" not in str(result) and "VUS" not in str(result)


@pytest.mark.parametrize("failure", [requests.Timeout(), Saved(500, ""), Saved(200, "<html>busy</html>")])
def test_clinvar_failure_is_lookup_failed(monkeypatch, failure):
    def post(*args, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Saved(404, ""))
    result = fetch_variant("1", 100, "A", "G", "hg19")
    assert result["status"] == "lookup_failed"
    assert result["classification"] is None


def test_myvariant_failure_without_clinvar_match_is_lookup_failed(monkeypatch):
    empty = Saved(200, '{"esearchresult": {"count": "0", "idlist": []}}')
    monkeypatch.setattr(requests, "post", lambda *a, **k: empty)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Saved(500, ""))
    assert fetch_variant("1", 100, "A", "G", "hg19")["status"] == "lookup_failed"


def test_too_many_hits_is_lookup_failed(monkeypatch):
    many = Saved(200, '{"esearchresult": {"count": "501", "idlist": []}}')
    monkeypatch.setattr(requests, "post", lambda *a, **k: many)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Saved(404, ""))
    assert fetch_variant("1", 100, "A", "G", "hg19")["status"] == "lookup_failed"


def test_unsupported_allele_makes_no_request(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("no request expected")

    monkeypatch.setattr(requests, "post", forbidden)
    monkeypatch.setattr(requests, "get", forbidden)
    assert fetch_variant("1", 100, "A", "<DEL>", "hg19")["status"] == "unsupported"


@pytest.mark.parametrize("name, germline", [
    ("braf_hg19", "Conflicting classifications of pathogenicity"),
    ("kras_g12d", "Pathogenic/Likely pathogenic"),
])
def test_somatic_is_separate_from_germline(replay, name, germline):
    result = replay(name)
    assert result["classification"] == germline
    assert result["somatic_impact"] == "Tier I - Strong"
    assert result["oncogenicity"] == "Oncogenic"


def test_record_without_somatic_entry_says_none(replay):
    result = replay("brca2_delins")
    assert result["somatic_impact"] is None and result["oncogenicity"] is None
