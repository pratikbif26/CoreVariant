# Requirements for the new HTML frontend

## From the usability review
- [x] **O1. Plain words.** No "Detected Loci", "Batch Pipeline" or "Authenticate Engine". Use "Variants in your file", "Check all variants", "Add Groq key".
- [x] **O2. Readable batch results.** One short row per variant; open a row to read its full report. Never put a whole report in a table cell.
- [x] **O3. Explain score codes.** SIFT and PolyPhen letters (such as `D`) get words next to them, without changing the fetched value.
- [x] **O5. Compressed files.** A `.vcf.gz` gets "unzip it first", not a silent or generic refusal.
- [x] **O6. Wrong build.** When the header names no build and every variant is "not found", suggest trying the other build.

## Essential items not yet built anywhere
- [x] **E2.** "Upload another VCF" replaces the file; the logo, "Back" and the browser's Back button go home.
- [x] **E5.** A short "How to use" note, and a prominent notice: research use only, and variants are sent to NCBI, MyVariant.info and Groq. No patient data.
- [x] **E8.** A batch shows progress and can be cancelled, keeping the finished rows.
- [ ] **E10.** Readable on a phone: title fits, build selector visible without opening a menu. The variant list sits above the report. Checked at phone size in a desktop browser only; check on a real phone.

## Kept from the old Streamlit screen
- [x] Results stay on screen after downloads and view changes; they clear when the file, build or sample changes.
- [x] "Try sample data" on the home screen (`GET /sample`, GRCh37).
- [x] Read files with `POST /parse` (body = the file; `?sample=NAME`). Show its `detail` message when it rejects a file.
- [x] Ask which sample when `needs_sample` is true. Show how many variants were `skipped`, any `unreadable` lines, and "genotype unknown".
- [x] Warn when the header's `build` differs from the selected one.
- [x] Look up each variant with `POST /interpret`. Facts need no key. Show `error` as an error, with no PDF export.
- [x] CSV from `POST /export/csv`, which adds the research-use column.

## Decided
- **Groq key.** The server's `GROQ_API_KEY` is used and the page then shows no key box; a visitor types their own only where the server has none.
- **PDF.** `POST /export/pdf`.
- **AI report limit.** The count left is shown when 5 or fewer remain.
