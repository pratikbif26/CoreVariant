"""HTTP API around the variant lookup and the report."""
import hashlib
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

REPORT_LIMIT = 20  # AI reports per Groq key in any one hour
REPORT_WINDOW = 3600
# shortcut: held in memory, so a restart clears it and several API processes would each count alone.
report_times: dict[str, list[float]] = {}
_report_lock = threading.Lock()
clock = time.monotonic


def minutes_until_allowed(api_key):
    """Takes one report slot and returns None, or says how long until one is free."""
    owner = hashlib.sha256(api_key.encode()).hexdigest()
    with _report_lock:
        now = clock()
        used = [t for t in report_times.get(owner, []) if now - t < REPORT_WINDOW]
        report_times[owner] = used
        if len(used) >= REPORT_LIMIT:
            return math.ceil((used[0] + REPORT_WINDOW - now) / 60)
        used.append(now)
    return None


def reports_left(api_key):
    used = report_times.get(hashlib.sha256(api_key.encode()).hexdigest(), [])
    return max(0, REPORT_LIMIT - sum(clock() - t < REPORT_WINDOW for t in used))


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
def interpret(request: InterpretRequest, x_groq_api_key: str | None = Header(None)) -> InterpretResponse:
    evidence = cached_lookup(request.chrom, request.pos, request.ref, request.alt, request.assembly)
    response = InterpretResponse(evidence=evidence)
    if evidence["status"] != "found":
        return response
    response.facts = format_facts(request.variant_id, evidence)
    key = x_groq_api_key or server_key()
    if request.summary and key:
        wait = minutes_until_allowed(key)
        if wait:
            response.error = (f"AI report limit reached ({REPORT_LIMIT} per hour). "
                              f"Try again in {wait} minutes. The database facts are still shown.")
            response.reports_left = 0
            return response
        response.reports_left = reports_left(key)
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
