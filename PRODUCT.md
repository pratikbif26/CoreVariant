# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two audiences, visitors first.

- **Visitors** judging the project. They have no VCF of their own, so their first minute runs on the built-in sample data.
- **Researchers and students** with a small VCF who want to check what public databases say about each variant.

## Product Purpose

Upload a small VCF and see what ClinVar and MyVariant.info say about each variant. Success means a person can **trace every claim**: each classification is shown with its review status, submissions and source, and they can tell fetched facts from AI-written text.

## Positioning

The classification always comes from ClinVar, never from a language model. Database facts are written by code; the model only summarises them. A failed or empty lookup is never turned into a classification.

## Operating Context

A person uploads a VCF or loads the sample, picks the genome build (and the sample, if the file has several), then checks one variant or all of them, and may export a PDF or CSV.

## Capabilities and Constraints

- The screen is the HTML page in `web/`, served by the FastAPI app. Its requirements are in `REDESIGN_CHECKLIST.md`.
- API: `GET /sample`, `POST /parse`, `POST /interpret`, `POST /export/csv`, `GET /health`.
- Files: at most 1 MB and 20 variants, rejected whole, never cut. hg19 (GRCh37) or hg38 (GRCh38).
- Lookups take several seconds per variant. AI reports: 20 per Groq key per hour. Facts need no key.
- Outcomes are "found", "not found", "lookup failed" or "unsupported". A missing value reads "not available", never "absent" or "rare".
- ClinVar germline and somatic classifications are shown separately.
- Variant positions and alleles go to NCBI and MyVariant.info; fetched fields and the VCF's variant ID go to Groq. No patient data.
- A failed AI report is shown as an error, with no PDF export of it.
- No logins, no database.
- Open decisions: where the Groq key comes from in a browser page; an API endpoint for PDF export; whether to show how many AI reports remain.

## Brand Commitments

- Name: CoreVariant.
- "Research use only. Not for diagnosis or treatment decisions." stays visible in the app and on every export.
- Plain language. No clinical or diagnostic claims, and no ACMG/AMP criteria.

## Evidence on Hand

- `docs/validation.md`: 28 of 28 pre-chosen variants gave the expected result. This is lookup accuracy, not clinical accuracy.
- Sample data: public ClinVar variants with made-up genotypes (`SAMPLE_VCF` in `src/vcf_parser.py`).
- No screenshot, users, testimonials or clinical validation exist. Do not invent them.

## Product Principles

1. Every claim traces to a named source.
2. Fetched facts and AI text are never confused.
3. Say what is unknown, and never fill a gap with a guess.
4. A first-time visitor gets a real result without a file or a key.

## Accessibility & Inclusion

WCAG 2.2 AA: contrast, keyboard use, screen reader labels, zoom and reflow, reduced motion. Must be readable on a phone.
