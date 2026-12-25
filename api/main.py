"""HTTP API around the variant lookup and the report."""
import hashlib
import math
import threading
import time
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from src.api_fetcher import fetch_variant
from src.export import to_csv
from src.llm_generator import ReportError, build_report, format_facts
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


class InterpretRequest(BaseModel):
    chrom: str = Field(pattern=r"^[A-Za-z0-9_.]{1,40}$")
    pos: int = Field(gt=0)
    ref: str
    alt: str
    assembly: Literal["hg19", "hg38"]
    variant_id: str


class InterpretResponse(BaseModel):
    evidence: dict
    facts: str | None = None  # report sections written by code; only when the variant was found
    report: str | None = None  # facts plus the LLM summary
    error: str | None = None  # why there is no report


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/interpret")
def interpret(request: InterpretRequest, x_groq_api_key: str | None = Header(None)) -> InterpretResponse:
    evidence = fetch_variant(request.chrom, request.pos, request.ref, request.alt, request.assembly)
    response = InterpretResponse(evidence=evidence)
    if evidence["status"] != "found":
        return response
    response.facts = format_facts(request.variant_id, evidence)
    if x_groq_api_key:
        wait = minutes_until_allowed(x_groq_api_key)
        if wait:
            response.error = (f"AI report limit reached ({REPORT_LIMIT} per hour). "
                              f"Try again in {wait} minutes. The database facts are still shown.")
            return response
        try:
            response.report = build_report(request.variant_id, evidence, x_groq_api_key)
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
