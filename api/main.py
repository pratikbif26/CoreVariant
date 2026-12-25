"""HTTP API around the variant lookup and the report."""
import math
import os
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.api_fetcher import fetch_variant
from src.export import to_csv
from src.llm_generator import ReportError, SummaryWithheld, build_report, format_facts
from src.pdf_exporter import generate_pdf_bytes
from src.vcf_parser import MAX_BYTES, SAMPLE_VCF, VcfError, parse_vcf

app = FastAPI(title="CoreVariant (research use only)")

REPORT_LIMIT = 20  # AI reports per visitor in any one hour
REPORT_WINDOW = 3600
DAY = 86400
# shortcut: held in memory, so a restart clears both counts and several API processes would each count alone.
report_times: dict[str, list[float]] = {}  # by visitor
day_times: list[float] = []  # the whole site, last 24 hours
_report_lock = threading.Lock()
clock = time.monotonic


def daily_limit():
    return int(os.getenv("DAILY_REPORT_LIMIT", "100"))


def visitor_address(request):
    """Who is asking. Render sits behind Cloudflare, which writes CF-Connecting-IP itself; the first
    X-Forwarded-For entry can be typed in by the visitor. Elsewhere no header is believed."""
    if os.getenv("RENDER"):  # set by Render
        address = request.headers.get("cf-connecting-ip")
        if address:
            return address
    return request.client.host if request.client else "unknown"


def _recent(times, now, window):
    return [t for t in times if now - t < window]


def take_report_slot(visitor):
    """Takes one AI report and returns None, or says which limit is reached and for how long."""
    with _report_lock:
        now = clock()
        day_times[:] = _recent(day_times, now, DAY)
        if len(report_times) > 1000:  # forget visitors whose hour is over
            for name in [n for n, times in report_times.items() if not _recent(times, now, REPORT_WINDOW)]:
                del report_times[name]
        used = report_times[visitor] = _recent(report_times.get(visitor, []), now, REPORT_WINDOW)
        if len(day_times) >= daily_limit():
            oldest = day_times[0] if day_times else now
            return (f"This site's daily limit of AI reports is used up. "
                    f"Try again in {math.ceil((oldest + DAY - now) / 3600)} hours.")
        if len(used) >= REPORT_LIMIT:
            return (f"AI report limit reached ({REPORT_LIMIT} per hour). "
                    f"Try again in {math.ceil((used[0] + REPORT_WINDOW - now) / 60)} minutes.")
        used.append(now)
        day_times.append(now)
    return None


def reports_left(visitor):
    now = clock()
    mine = REPORT_LIMIT - len(_recent(report_times.get(visitor, []), now, REPORT_WINDOW))
    return max(0, min(mine, daily_limit() - len(_recent(day_times, now, DAY))))


CACHE_SECONDS = 3600
# Lets "Show summary" reuse the lookup already on screen. In memory, one process.
found_cache: dict[tuple, tuple[float, dict]] = {}


def cached_lookup(*variant):
    hit = found_cache.get(variant)
    if hit and clock() - hit[0] < CACHE_SECONDS:
        return hit[1]
    evidence = fetch_variant(*variant)
    # Failures are never kept, so trying again really does try again.
    if evidence["status"] == "found" and evidence.get("myvariant_status") != "failed":
        if len(found_cache) >= 500:
            found_cache.clear()
        found_cache[variant] = (clock(), evidence)
    return evidence


class InterpretRequest(BaseModel):
    chrom: str = Field(pattern=r"^[A-Za-z0-9_.]{1,40}$")
    pos: int = Field(gt=0)
    ref: str
    alt: str
    assembly: Literal["hg19", "hg38"]
    variant_id: str
    summary: bool = True  # False: database facts only, no AI request


class InterpretResponse(BaseModel):
    evidence: dict
    facts: str | None = None  # report sections written by code; only when the variant was found
    report: str | None = None  # facts plus the LLM summary
    error: str | None = None  # why there is no report
    reports_left: int | None = None  # AI summaries left this hour, after one was asked for
    notice: str | None = None  # the AI answered but its text failed the fact check


def server_key():
    return os.getenv("GROQ_API_KEY", "").strip()


@app.get("/config")
def config():
    """What the screen needs to know. Says whether there is a key, never what it is."""
    return {"server_key": bool(server_key()), "report_limit": REPORT_LIMIT}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/interpret")
def interpret(request: InterpretRequest, http: Request, x_groq_api_key: str | None = Header(None)) -> InterpretResponse:
    evidence = cached_lookup(request.chrom, request.pos, request.ref, request.alt, request.assembly)
    response = InterpretResponse(evidence=evidence)
    if evidence["status"] != "found":
        return response
    response.facts = format_facts(request.variant_id, evidence)
    key = x_groq_api_key or server_key()
    if request.summary and key:
        visitor = visitor_address(http)
        full = take_report_slot(visitor)
        if full:
            response.error = f"{full} The database facts are still shown."
            response.reports_left = 0
            return response
        response.reports_left = reports_left(visitor)
        try:
            response.report = build_report(request.variant_id, evidence, key)
        except SummaryWithheld as e:
            response.notice = str(e)
        except ReportError as e:
            response.error = str(e)
    return response


class CsvRequest(BaseModel):
    rows: list[dict[str, str]] = Field(min_length=1, max_length=20)


@app.get("/sample", response_class=PlainTextResponse)
def sample():
    return SAMPLE_VCF


@app.post("/parse")
async def parse(request: Request, sample: str | None = None):
    """The request body is the VCF file itself."""
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_BYTES:
            break  # parse_vcf rejects it; no need to hold the rest
    try:
        return parse_vcf(bytes(data), sample)
    except VcfError as e:
        raise HTTPException(413 if e.too_large else 422, str(e)) from e


@app.post("/export/csv")
def export_csv(request: CsvRequest):
    return Response(to_csv(request.rows), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="CoreVariant_Batch_Summary.csv"'})


class PdfRequest(BaseModel):
    variant_id: str = Field(max_length=200)
    gene: str = Field(max_length=100)
    classification: str = Field(max_length=200)
    text: str = Field(max_length=20000)


@app.post("/export/pdf")
def export_pdf(request: PdfRequest):
    return Response(generate_pdf_bytes(request.text, request.variant_id, request.gene, request.classification),
                    media_type="application/pdf")


# Last, so the routes above win over files of the same name.
app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "web", html=True))
