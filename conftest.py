import pytest


@pytest.fixture(autouse=True)
def fresh_report_limit():
    """The AI report limit is held in the API process; start every test with none used."""
    import api.main

    getattr(api.main, "report_times", {}).clear()
    getattr(api.main, "day_times", []).clear()


@pytest.fixture(autouse=True)
def no_shared_state(monkeypatch):
    """No cached lookups and no real server key inside tests."""
    import api.main

    getattr(api.main, "found_cache", {}).clear()
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
