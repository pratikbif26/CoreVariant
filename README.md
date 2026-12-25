# CoreVariant

Upload a VCF and see what public databases say about each variant.

> **Research use only.** Not for diagnosis, treatment or any clinical decision.

<!-- Screenshot: save it as docs/screenshot.png, then replace the line below with
![CoreVariant showing a variant evidence report](docs/screenshot.png) -->
_Screenshot coming soon._

## What it does

- Looks up each variant in **ClinVar** and shows the germline classification, review status and every submission, with a warning when submissions disagree.
- Shows ClinVar's **somatic** (tumour) clinical impact and oncogenicity separately from germline.
- Adds **gnomAD** allele frequency and in-silico scores (CADD, REVEL, SIFT, PolyPhen-2) from MyVariant.info. A missing value reads `not available`.
- Adds the gene's full name and summary (NCBI Gene), the protein change and consequence, and the conditions named in ClinVar submissions. Frequencies, score codes and review status are put into words by code (`src/plain.py`), each with its source.
- On request, asks an LLM (Groq, `openai/gpt-oss-120b` by default) to explain those fields in plain English. The text is checked in code: a number or classification that is not in the data, advice, or a reason for disagreement gets one retry, then no summary is shown. **The check cannot catch every unsupported statement**, so read the summary against the facts above it. The classification always comes from ClinVar, never from the model.
- If the file has genotypes, skips variants the chosen sample does not carry and says how many. Unreported genotypes show as "genotype unknown".
- Has sample data built in, so you can try it without a file. Database facts need no Groq key.
- Checks the whole file, with a progress count and Cancel, then exports a PDF per variant or a CSV of the list. The AI summary is written only when you ask for it. Supports hg19 (GRCh37) and hg38 (GRCh38): the build is read from the file header, and if the header names none, the page asks before looking anything up.

Each variant ends as **found**, **not found**, **lookup failed** or **unsupported**. A failed or empty lookup is never turned into a classification.

## Lookup accuracy

In a test of 28 variants chosen before running it, **28 of 28** gave the expected result: the right ClinVar record and classification, or "not found" for made-up variants. See [the full table and its limits](docs/validation.md).

This is **lookup accuracy**, not clinical or diagnostic accuracy. It shows the app finds the right ClinVar record, not that the record is right.

## How it works

```
VCF -> web page (web/) -> FastAPI (api/main.py) -> NCBI ClinVar      classification
                                                -> MyVariant.info    frequency, scores
                                                -> Groq              summary of the fields
```

## Run it

Get a [Groq API key](https://console.groq.com/keys). Set the `GROQ_API_KEY` environment variable (with Docker, a line in a `.env` file also works), or, if none is set, type a key on the page. A key set on the server is used by everyone who can open the page.

**With Docker**

```bash
git clone https://github.com/pratikbif26/CoreVariant.git
cd CoreVariant
docker compose up --build
```

Open http://localhost:8000. If that port is taken, use `PORT=8010 docker compose up --build`.

**Without Docker** (Python 3.12)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn api.main:app --port 8000
```

Run the tests with `.venv/bin/pytest`. They use saved responses and need no network or key. The screen tests need a browser once: `.venv/bin/playwright install chromium`.

## Your data

Each variant's position and alleles are sent to **NCBI** and **MyVariant.info**. The fetched fields, plus the variant's ID from your VCF, are sent to **Groq**. The app does not save uploads to disk. Do not upload identifiable patient data.

## Limits

- **The AI summary can be wrong.** It is withheld if it contains a classification, number or ID that is not in the fields, but it can still misquote wording. Trust the fields above it.
- **Indels should be left-aligned** (`bcftools norm`). Other alignments may not be found, and repeats longer than 50 bases can be missed.
- **Frequency and scores can be missing** for indels that MyVariant.info files under a different ID. This does not mean the variant is uncommon.
- Only DNA sequence changes are supported, not symbolic alleles such as `<DEL>`.
- The app applies no ACMG/AMP criteria.
- Files are limited to 1 MB and 20 variants. Larger files are rejected whole, never cut.
- A lookup takes several seconds. The API allows 20 AI reports per Groq key per hour; restarting it resets the count.
- The app has no login. Run it on your own machine.

## Credits
- 3D model: nucleosome structure [PDB 1KX5](https://www.rcsb.org/structure/1KX5) (Davey et al., 2002), turned into a mesh by `scripts/build_nucleosome.py`. The highlighted base pair is an illustration, not a real variant.
- [Three.js](https://threejs.org) (MIT, licence in `web/vendor/three`).
- Gloock and Tenor Sans fonts (SIL Open Font License).
