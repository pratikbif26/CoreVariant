import csv
import io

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


def test_sample_data_round_trips_through_parse():
    text = client.get("/sample").text
    body = client.post("/parse", content=text.encode()).json()
    assert body["variants"] and body["build"] == "hg19"


@pytest.mark.parametrize("content, status, words", [
    (b"", 422, "empty"),
    (b"x" * (1024 * 1024 + 1), 413, "1 MB"),
    ("#CHROM\n".encode() + b"".join(b"1\t%d\t.\tC\tA\n" % i for i in range(1, 22)), 413, "limit is 20"),
])
def test_parse_rejects_with_a_reason(content, status, words):
    response = client.post("/parse", content=content)
    assert response.status_code == status
    assert words in response.json()["detail"]


def test_report_limit_is_kept_by_the_server(lookup):
    for _ in range(20):
        assert client.post("/interpret", json=BODY, headers=KEY).json()["report"] == "the report"
    body = client.post("/interpret", json=BODY, headers=KEY).json()
    assert body["report"] is None and body["facts"]
    assert "limit" in body["error"] and "minutes" in body["error"]


def ask(address=None, key=KEY, **headers):
    if address:
        headers["CF-Connecting-IP"] = address
    return client.post("/interpret", json=BODY, headers={**key, **headers}).json()


def test_report_limit_is_per_visitor_and_expires(lookup, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(api.main, "clock", lambda: now[0])
    monkeypatch.setenv("RENDER", "true")
    for _ in range(20):
        ask("1.1.1.1")
    assert ask("1.1.1.1", key={"X-Groq-Api-Key": "another"})["report"] is None  # a new key is no way round
    assert ask("2.2.2.2")["report"] == "the report"
    now[0] += 3601
    assert ask("1.1.1.1")["report"] == "the report"


@pytest.mark.parametrize("on_render", [False, True])
def test_a_made_up_forwarded_address_is_not_believed(lookup, monkeypatch, on_render):
    monkeypatch.setenv("RENDER", "true" if on_render else "")
    for n in range(21):
        # Off Render even CF-Connecting-IP is just something the visitor typed.
        last = ask(None if on_render else f"9.9.9.{n}", **{"X-Forwarded-For": f"8.8.8.{n}"})
    assert last["report"] is None


def test_the_whole_site_has_a_daily_total(lookup, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(api.main, "clock", lambda: now[0])
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("DAILY_REPORT_LIMIT", "3")
    assert [ask(f"1.1.1.{n}")["reports_left"] for n in range(3)] == [2, 1, 0]
    body = ask("2.2.2.2")
    assert body["report"] is None and body["facts"] and "daily limit" in body["error"]
    now[0] += 86401
    assert ask("2.2.2.2")["report"] == "the report"


def test_lookups_without_a_report_do_not_use_up_the_limit(lookup):
    for _ in range(25):
        client.post("/interpret", json=BODY)
    assert client.post("/interpret", json=BODY, headers=KEY).json()["report"] == "the report"


def test_csv_keeps_its_columns_and_says_research_use_only():
    rows = [{"Variant": "=cmd()", "Summary": "line one\nline, two"}, {"Variant": "v2", "Summary": "s"}]
    response = client.post("/export/csv", json={"rows": rows})
    table = list(csv.DictReader(io.StringIO(response.text)))
    assert list(table[0]) == ["Variant", "Summary", "Notice"]
    assert [row["Notice"].startswith("Research use only") for row in table] == [True, True]
    assert table[0]["Variant"] == "'=cmd()"  # not run as a spreadsheet formula
    assert table[0]["Summary"] == "line one\nline, two"


def test_summary_false_skips_the_llm(lookup):
    body = client.post("/interpret", json={**BODY, "summary": False}, headers=KEY).json()
    assert body["facts"] and body["report"] is None and body["error"] is None
    assert api.main.report_times == {}


def test_server_key_is_used_when_the_visitor_sends_none(lookup, monkeypatch):
    used = []
    monkeypatch.setattr(api.main, "build_report", lambda v, e, key: used.append(key) or "r")
    monkeypatch.setenv("GROQ_API_KEY", "server-key")
    assert client.post("/interpret", json=BODY).json()["reports_left"] == 19
    client.post("/interpret", json=BODY, headers=KEY)
    assert used == ["server-key", "secret-key"]
    assert client.get("/config").json() == {"server_key": True, "report_limit": 20}
    assert "server-key" not in client.get("/config").text


def test_a_found_lookup_is_reused(monkeypatch):
    calls = []
    found = {"status": "found", "myvariant_status": "ok", "submissions": []}
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: calls.append(a) or found)
    client.post("/interpret", json=BODY)
    client.post("/interpret", json=BODY)
    assert len(calls) == 1


def test_a_failed_lookup_is_not_reused(monkeypatch):
    calls = []
    failed = {"status": "lookup_failed"}
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: calls.append(a) or failed)
    client.post("/interpret", json=BODY)
    client.post("/interpret", json=BODY)
    assert len(calls) == 2


def test_pdf_export():
    body = {"variant_id": "v", "gene": "BRAF", "classification": "Pathogenic", "text": "## Variant\n- Gene: BRAF"}
    response = client.post("/export/pdf", json=body)
    assert response.headers["content-type"] == "application/pdf" and response.content.startswith(b"%PDF")
    assert client.post("/export/pdf", json={**body, "text": "x" * 20001}).status_code == 422


def test_the_screen_is_served():
    page = client.get("/")
    assert page.status_code == 200 and "Research use only" in page.text
    assert client.get("/app.js").status_code == 200
