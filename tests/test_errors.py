"""Plain messages for no internet and rate limits."""
import httpx
import pytest
import requests
from groq import APIConnectionError, AuthenticationError, RateLimitError

from src import clinvar, llm_generator

REQUEST = httpx.Request("POST", "https://example.invalid")


def status_error(kind, code):
    return kind("raw {json: dump}", response=httpx.Response(code, request=REQUEST), body=None)


@pytest.mark.parametrize("failure, words", [
    (requests.ConnectionError(), "internet connection"),
    (requests.Timeout(), "internet connection"),
    (429, "limiting requests"),
    (503, "having problems"),
])
def test_clinvar_errors_are_plain(monkeypatch, failure, words):
    def post(*args, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return type("R", (), {"status_code": failure})

    monkeypatch.setattr(clinvar.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(clinvar.LookupFailed, match=words):
        clinvar.lookup_clinvar("1", 100, "A", "G", "hg19")


@pytest.mark.parametrize("failure, words", [
    (status_error(RateLimitError, 429), "rate limit"),
    (status_error(AuthenticationError, 401), "rejected the API key"),
    (APIConnectionError(request=REQUEST), "internet connection"),
])
def test_groq_errors_are_plain(monkeypatch, failure, words):
    class Client:
        def __init__(self, api_key):
            self.chat = self.completions = self

        def create(self, **kwargs):
            raise failure

    monkeypatch.setattr(llm_generator, "Groq", Client)
    with pytest.raises(llm_generator.ReportError, match=words) as error:
        llm_generator.build_report("v", {}, "key")
    assert "dump" not in str(error.value)
