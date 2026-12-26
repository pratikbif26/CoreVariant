<p align="center"><img src="docs/img/banner.png" alt="CoreVariant: from variant to evidence" width="100%"></p>

<h1 align="center">🧬 CoreVariant</h1>
<p align="center"><b>Upload a VCF and see what public databases say about each variant.</b></p>

<p align="center">
  <a href="https://corevariant.onrender.com/"><img alt="Live demo" src="https://img.shields.io/badge/live%20demo-corevariant.onrender.com-2fe6ff"></a>
  <a href="https://github.com/pratikbif26/CoreVariant/actions/workflows/test.yml"><img alt="tests" src="https://github.com/pratikbif26/CoreVariant/actions/workflows/test.yml/badge.svg"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="Three.js" src="https://img.shields.io/badge/Three.js-3D-000000?logo=threedotjs&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/run%20with-Docker-2496ED?logo=docker&logoColor=white">
  <img alt="Research use only" src="https://img.shields.io/badge/status-research%20use%20only-orange">
</p>

<p align="center">
  <a href="https://corevariant.onrender.com/"><b>▶ Open the live demo</b></a><br>
  <sub>Free hosting: the first visit after a quiet spell can take a while to wake.</sub>
</p>

> [!IMPORTANT]
> **Research use only.** Not for diagnosis, treatment or any clinical decision. Do not upload identifiable patient data.

![CoreVariant results for the sample data: chromosomes, the evidence for one variant and the variant list](docs/screenshot.png)

---

## ✨ What it does

- Looks up each variant in **ClinVar** and shows the germline classification, review status and every submission, with a warning when submissions disagree.
- Shows ClinVar's **somatic** (tumour) clinical impact and oncogenicity separately from germline.
- Adds **gnomAD** allele frequency and in-silico scores (CADD, REVEL, SIFT, PolyPhen-2) from MyVariant.info. A missing value reads `not available`.
- Adds the gene's full name and summary (NCBI Gene), the protein change and consequence, and the conditions named in ClinVar submissions. Frequencies, score codes and review status are put into words by code (`src/plain.py`), each naming its source.
- On request, asks an LLM (Groq, `openai/gpt-oss-120b` by default) to explain those fields in plain English. The text is checked in code: a number or classification that is not in the data, advice, or a reason for disagreement gets one retry, then no summary is shown. **The check cannot catch every unsupported statement**, so read the summary against the facts above it. The classification always comes from ClinVar, never from the model.
- If the file has genotypes, skips variants the chosen sample does not carry and says how many. Unreported genotypes show as "genotype unknown".
- Has sample data built in, so you can try it without a file. Database facts need no Groq key.
- Checks the whole file, with a progress count and Cancel, then exports a PDF per variant or a CSV of the list. The AI summary is written only when you ask for it. Supports hg19 (GRCh37) and hg38 (GRCh38): the build is read from the file header, and if the header names none, the page asks before looking anything up.

Each variant ends as **found**, **not found**, **lookup failed** or **unsupported**. A failed or empty lookup is never turned into a classification.

## 📈 Lookup accuracy

In a test of 28 variants chosen before running it, **28 of 28** gave the expected result: the right ClinVar record and classification, or "not found" for made-up variants. See [the full table and its limits](docs/validation.md).

| SNV | Deletion | Insertion | Benign | VUS | Conflicting | Not in ClinVar |
|---|---|---|---|---|---|---|
| 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |

This is **lookup accuracy**, not clinical or diagnostic accuracy. It shows the app finds the right ClinVar record, not that the record is right.

## 🛠 Tech stack

| Part | Tools |
|---|---|
| Server | Python 3.12, FastAPI, Uvicorn, requests, fpdf2 (PDF), Groq client |
| Page | Plain HTML, CSS and JavaScript with no build step; Three.js for the 3D scene (kept in the repo, no CDN) |
| Tests | pytest, with Playwright for the page; run by GitHub Actions |
| Run | One Docker image; `render.yaml` for Render |

## 🔀 How it works

```mermaid
flowchart LR
    A[VCF] --> B[Web page<br/>web/]
    B --> C[FastAPI<br/>api/main.py]
    C --> D[NCBI ClinVar<br/>classification]
    C --> E[MyVariant.info<br/>frequency, scores]
    C --> F[NCBI Gene<br/>name, summary]
    D --> G[Facts written by code]
    E --> G
    F --> G
    G -. on request .-> H[Groq<br/>summary, checked in code]
```

## 🚀 Run it

Get a [Groq API key](https://console.groq.com/keys). Set the `GROQ_API_KEY` environment variable (with Docker, a line in a `.env` file also works), or, if none is set, type a key on the page. A key set on the server is used by everyone who can open the page, within the limits below.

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

**On Render** (free plan): create a Blueprint from this repository (`render.yaml`) and enter `GROQ_API_KEY` when asked. `DAILY_REPORT_LIMIT` (default 100) caps AI summaries for the whole site.

## 🔒 Your data

Each variant's position and alleles are sent to **NCBI** and **MyVariant.info**. The fetched fields, plus the variant's ID from your VCF, are sent to **Groq**. The app does not save uploads to disk. If you use a hosted copy, your file is sent to that server. Do not upload identifiable patient data.

## ⚠️ Limits

- **The AI summary can be wrong.** It is withheld if it contains a classification, number or ID that is not in the fields, but it can still misquote wording. Trust the fields above it.
- **Indels should be left-aligned** (`bcftools norm`). Other alignments may not be found, and repeats longer than 50 bases can be missed.
- **Frequency and scores can be missing** for indels that MyVariant.info files under a different ID. This does not mean the variant is uncommon.
- Only DNA sequence changes are supported, not symbolic alleles such as `<DEL>`.
- The app applies no ACMG/AMP criteria.
- Files are limited to 1 MB and 20 variants. Larger files are rejected whole, never cut.
- A lookup takes several seconds.
- AI summaries are limited to 20 per visitor per hour and 100 per day for the whole site. The database facts are still shown after a limit. The counts are held in memory, so they reset when the server restarts, which includes a free Render service waking from sleep.
- The app has no login.
- The source named for each plain-English definition has not all been checked against that source's page.
- Tested in Chromium on a desktop, including a phone-sized window. Not tested on a real phone, Safari or Firefox.
- The AI summary has no measured accuracy; only the lookup does.

## 🙏 Credits
- 3D model: nucleosome structure [PDB 1KX5](https://www.rcsb.org/structure/1KX5) (Davey et al., 2002), turned into a mesh by `scripts/build_nucleosome.py`. The highlighted base pair is an illustration, not a real variant.
- [Three.js](https://threejs.org) (MIT, licence in `web/vendor/three`).
- Gloock and Tenor Sans fonts (SIL Open Font License).
