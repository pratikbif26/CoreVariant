"""Drives web/ in a headless browser. The lookup and the LLM are replaced: no network, no real key.

Needs a browser once: `playwright install chromium`, or set CHROMIUM_PATH to one you have.
"""
import os
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

import api.main
from src.llm_generator import ReportError, SummaryWithheld

HIT = {
    "status": "found", "message": "", "gene": "G", "classification": "Pathogenic", "assembly": "hg19",
    "review_status": "reviewed by expert panel", "conflict": False, "accession": "VCV1", "polyphen": "D",
    "submissions": [{"accession": "SCV1", "submitter": "lab", "classification": None, "review_status": None}],
}
COLUMNS = "#CHROM\tPOS\tID\tREF\tALT\n"
HEADER = "##reference=GRCh37\n" + COLUMNS


@pytest.fixture(scope="module")
def url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(api.main.app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        launched = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
        yield launched
        launched.close()


@pytest.fixture
def page(url, browser, monkeypatch):
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: dict(HIT))
    # The still layout: no WebGL frames to wait for. The live scene has its own tests below.
    opened = browser.new_page(reduced_motion="reduce")
    errors = []
    opened.on("pageerror", lambda e: errors.append(str(e)))
    opened.on("dialog", lambda d: errors.append(d.message))
    opened.goto(url)
    yield opened
    opened.close()
    assert errors == []


def upload(page, name, text):
    page.locator("[data-action=upload]:visible").click()
    page.check("#consent")
    page.set_input_files("#file", {"name": name, "mimeType": "text/plain", "buffer": text.encode()})


def test_sample_checks_everything_and_asks_for_no_summary(page, monkeypatch):
    made = []
    monkeypatch.setenv("GROQ_API_KEY", "server-key")
    monkeypatch.setattr(api.main, "build_report", lambda v, e, k: made.append(k) or "## Summary (AI-generated)\n### In short\nshort text")
    page.reload()
    page.click("#sample")
    expect(page.locator("#progress")).to_have_text("4 of 4 checked", timeout=15000)
    expect(page.locator("#panel")).to_contain_text("ClinVar germline: Pathogenic")
    expect(page.locator("#panel")).to_contain_text("D (probably damaging)")
    assert made == []
    page.click(".ai button")
    expect(page.locator(".ai")).to_contain_text("short text")
    assert made == ["server-key"]
    expect(page.locator(".exports button")).to_be_visible()


def test_a_file_cannot_be_chosen_before_consent(page):
    page.click("#intro [data-action=upload]")
    expect(page.locator("#file")).to_be_disabled()


@pytest.mark.parametrize("name,text,message", [
    ("a.vcf.gz", "x", "Unzip it first"),
    ("big.vcf", HEADER + "1\t5\t.\tA\tG\n" * 21, "the limit is 20"),
])
def test_unusable_files_say_why(page, name, text, message):
    upload(page, name, text)
    expect(page.locator("#messages")).to_contain_text(message)


def test_missing_key_keeps_pdf_but_a_failed_summary_does_not(page, monkeypatch):
    def fail(*a):
        raise ReportError("Groq rejected the API key.")

    monkeypatch.setattr(api.main, "build_report", fail)
    upload(page, "a.vcf", HEADER + "1\t5\tv\tA\tG\n")
    page.click(".ai button")
    expect(page.locator(".ai")).to_contain_text("Enter a Groq key")
    expect(page.locator(".exports button")).to_be_visible()
    page.fill(".ai input", "wrong")
    page.click(".ai button")
    expect(page.locator(".ai")).to_contain_text("Groq rejected the API key.")
    expect(page.locator(".exports button")).to_have_count(0)


def test_text_from_the_file_is_never_markup(page):
    upload(page, "a.vcf", HEADER + "1\t5\t<img src=x onerror=alert(1)>\tA\tG\n")
    expect(page.locator("#panel h2")).to_contain_text("<img src=x")


def test_nothing_found_suggests_the_other_build(page, monkeypatch):
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: {"status": "not_found", "message": "Not found."})
    upload(page, "a.vcf", COLUMNS + "1\t5\tv\tA\tG\n")
    page.click("#messages button:has-text('hg19')")
    expect(page.locator("#messages button")).to_have_text("Try hg38")
    expect(page.locator("#panel")).to_contain_text("Not found.")


def test_cancel_keeps_finished_rows_and_start_over_clears(page, monkeypatch):
    release = threading.Event()

    def slow(chrom, pos, *a):
        if pos == 6:
            release.wait(10)
        return dict(HIT)

    monkeypatch.setattr(api.main, "fetch_variant", slow)
    upload(page, "a.vcf", HEADER + "1\t5\ta\tA\tG\n1\t6\tb\tA\tG\n")
    expect(page.locator("#progress")).to_have_text("1 of 2 checked")
    page.click("#cancel")
    expect(page.locator("#list button").nth(1)).to_contain_text("Not checked (cancelled)")
    expect(page.locator("#csv")).to_be_visible()
    release.set()


def test_first_screen_is_only_the_name_and_tagline(page):
    expect(page.locator("#hero")).to_have_text("CoreVariant From variant to evidence.", use_inner_text=False)
    expect(page.locator("button:visible, header:visible")).to_have_count(2)  # the two in the second section
    expect(page.locator("#intro button:visible")).to_have_count(2)
    expect(page.locator("#intro")).to_contain_text("Research use only")


def test_reduced_motion_gets_a_still_page(page):
    expect(page.locator("#poster")).to_be_visible()
    expect(page.locator("#gl")).to_be_hidden()
    assert page.evaluate("document.documentElement.classList.contains('live')") is False


def test_the_live_scene_ends_on_working_buttons(url, browser):
    opened = browser.new_page()
    errors = []
    opened.on("pageerror", lambda e: errors.append(str(e)))
    opened.goto(url)
    opened.wait_for_selector("#scene.ready", timeout=60000)
    expect(opened.locator("#intro")).to_have_css("opacity", "0")
    opened.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
    expect(opened.locator("#intro")).to_have_css("opacity", "1", timeout=30000)
    opened.click("#intro [data-action=upload]")
    expect(opened.locator("#upload-dialog")).to_be_visible()
    opened.close()
    assert errors == []


def test_without_webgl_the_still_page_stays_and_works(url, browser):
    opened = browser.new_page()
    opened.add_init_script("HTMLCanvasElement.prototype.getContext = () => null")
    opened.goto(url)
    opened.wait_for_timeout(1500)
    expect(opened.locator("#poster")).to_be_visible()
    opened.click("#sample")
    expect(opened.locator("#results")).to_be_visible()
    opened.close()


def test_a_file_without_a_build_is_asked_about_before_any_lookup(page, monkeypatch):
    asked = []
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: asked.append(a[-1]) or dict(HIT))
    upload(page, "a.vcf", COLUMNS + "1\t5\tv\tA\tG\n")
    expect(page.locator("#messages")).to_contain_text("does not name a genome build")
    page.wait_for_timeout(200)
    assert asked == []
    page.click("#messages button:has-text('hg38')")
    expect(page.locator("#progress")).to_have_text("1 of 1 checked")
    assert asked == ["hg38"]
    expect(page.locator("#assembly")).to_have_value("hg38")


def test_header_build_is_used_and_changing_it_warns_and_reruns(page, monkeypatch):
    asked = []
    monkeypatch.setattr(api.main, "fetch_variant", lambda *a: asked.append(a[-1]) or dict(HIT))
    upload(page, "a.vcf", "##reference=GRCh38\n" + COLUMNS + "1\t7\tv\tA\tG\n")
    expect(page.locator("#assembly")).to_have_value("hg38")
    expect(page.locator("#progress")).to_have_text("1 of 1 checked")
    page.select_option("#assembly", "hg19")
    expect(page.locator("#messages")).to_contain_text("header says hg38, but hg19 is selected")
    expect(page.locator("#progress")).to_have_text("1 of 1 checked")
    assert asked == ["hg38", "hg19"]


@pytest.mark.parametrize("leave", ["#back", "#logo", "browser"])
def test_every_way_back_reaches_home(page, leave):
    upload(page, "a.vcf", HEADER + "1\t5\tv\tA\tG\n")
    expect(page.locator("#results")).to_be_visible()
    page.go_back() if leave == "browser" else page.click(leave)
    expect(page.locator("#intro")).to_be_visible()
    expect(page.locator("#results")).to_be_hidden()
    page.go_forward()
    expect(page.locator("#panel")).to_contain_text("Pathogenic")


def test_server_key_hides_the_key_box_even_after_a_failure(page, monkeypatch):
    def fail(*a):
        raise ReportError("Groq rejected the API key.")

    monkeypatch.setenv("GROQ_API_KEY", "server-key")
    monkeypatch.setattr(api.main, "build_report", fail)
    page.reload()
    upload(page, "a.vcf", HEADER + "1\t5\tv\tA\tG\n")
    page.click(".ai button")
    expect(page.locator(".ai")).to_contain_text("Groq rejected the API key.")
    expect(page.locator(".ai input")).to_have_count(0)
    assert "server-key" not in page.content()


def test_marker_names_the_variant_and_opens_it(page):
    upload(page, "a.vcf", HEADER + "1\t5000000\tfirst\tA\tG\n2\t9000000\tsecond\tA\tG\n")
    expect(page.locator("#progress")).to_have_text("2 of 2 checked")
    marker = page.locator(".marker").nth(1)
    marker.focus()
    expect(page.locator("#tip")).to_contain_text("second A>G")
    expect(page.locator("#tip")).to_contain_text("chr2:9,000,000")
    expect(page.locator("#tip")).to_contain_text("ClinVar: Pathogenic")
    page.keyboard.press("Escape")
    expect(page.locator("#tip")).to_be_hidden()
    marker.hover()
    expect(page.locator("#tip")).to_be_visible()
    marker.click()
    expect(page.locator("#panel h2")).to_have_text("second A>G")


def test_phone_puts_the_list_above_the_report(page):
    page.set_viewport_size({"width": 390, "height": 844})
    upload(page, "a.vcf", HEADER + "1\t5\tv\tA\tG\n")
    expect(page.locator("#progress")).to_have_text("1 of 1 checked")
    assert page.locator("#list").bounding_box()["y"] < page.locator("#panel").bounding_box()["y"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_withheld_summary_says_so_and_keeps_the_pdf(page, monkeypatch):
    def withheld(*a):
        raise SummaryWithheld("No AI summary is shown.")

    monkeypatch.setenv("GROQ_API_KEY", "server-key")
    monkeypatch.setattr(api.main, "build_report", withheld)
    page.reload()
    upload(page, "a.vcf", HEADER + "1\t5\tv\tA\tG\n")
    page.click(".ai button")
    expect(page.locator(".ai")).to_contain_text("No AI summary is shown.")
    expect(page.locator(".exports button")).to_be_visible()
