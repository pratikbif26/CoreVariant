# Requirements for the new HTML frontend

## From the usability review
- [ ] **O1. Plain words.** No "Detected Loci", "Batch Pipeline" or "Authenticate Engine". Use "Variants in your file", "Check all variants", "Add Groq key".
- [ ] **O2. Readable batch results.** One short row per variant; open a row to read its full report. Never put a whole report in a table cell.
- [ ] **O3. Explain score codes.** SIFT and PolyPhen letters (such as `D`) get words next to them, without changing the fetched value.
- [ ] **O5. Compressed files.** A `.vcf.gz` gets "unzip it first", not a silent or generic refusal.
- [ ] **O6. Wrong build.** When the header names no build and every variant is "not found", suggest trying the other build.

## Essential items not yet built anywhere
- [ ] **E2.** "Start over" clears the file and results; "Back to variant list" leaves a report.
- [ ] **E5.** A short "How to use" note, and a prominent notice: research use only, and variants are sent to NCBI, MyVariant.info and Groq. No patient data.
- [ ] **E8.** A batch shows progress and can be cancelled, keeping the finished rows.
- [ ] **E10.** Readable on a phone: title fits, build selector visible without opening a menu. Check on a real phone.

## Keep what Streamlit does now
- [ ] Results stay on screen after downloads and view changes; they clear when the file, build or sample changes.
- [ ] "Try sample data" (`GET /sample`, GRCh37).
- [ ] Read files with `POST /parse` (body = the file; `?sample=NAME`). Show its `detail` message when it rejects a file.
- [ ] Ask which sample when `needs_sample` is true. Show how many variants were `skipped`, any `unreadable` lines, and "genotype unknown".
- [ ] Warn when the header's `build` differs from the selected one.
- [ ] Look up each variant with `POST /interpret`. Facts need no key. Show `error` as an error, with no PDF export.
- [ ] CSV from `POST /export/csv`, which adds the research-use column.

## Decide before building
- [ ] **Groq key.** The API only takes it in the `X-Groq-Api-Key` header. A browser page has no server secrets, so either the user types a key or the API is changed to read `GROQ_API_KEY` itself.
- [ ] **PDF.** It is made inside Streamlit (`src/pdf_exporter.py`); the new frontend needs an API endpoint for it.
- [ ] **AI report limit.** It is counted per key per hour. Decide whether the screen shows how many are left (the rest of O8).
