"""HTTP API around the variant lookup and the report."""
from typing import Literal

from fastapi import FastAPI, Header
from pydantic import BaseModel, Field

from src.api_fetcher import fetch_variant
from src.llm_generator import ReportError, build_report, format_facts

app = FastAPI(title="CoreVariant (research use only)")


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
        try:
            response.report = build_report(request.variant_id, evidence, x_groq_api_key)
        except ReportError as e:
            response.error = str(e)
    return response
