import pytest


@pytest.fixture(autouse=True)
def fresh_report_limit():
    """The AI report limit is held in the API process; start every test with none used."""
    import api.main

    getattr(api.main, "report_times", {}).clear()
