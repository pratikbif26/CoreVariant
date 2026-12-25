# ⚡ CoreVariant: AI Clinical Interpretation Engine

CoreVariant is a containerized Bioinformatics application that bridges raw genomic data (VCF) with live global databases and Large Language Models (LLMs) to produce variant evidence reports. 

Built to accelerate genomic triage, CoreVariant dynamically fetches live consensus data and utilizes **gpt-oss-120b** via Retrieval-Augmented Generation (RAG) to generate structured clinical insights, complete with professional PDF export functionality.

## 🧬 Architecture & Tech Stack
- **Frontend & UI:** Streamlit (Custom Venice-AI Dark Theme)
- **Data Parsing:** Pandas, custom VCF parsing logic
- **Live Database Integration:** MyVariant.info REST API (fetching live ClinVar & dbSNP consensus)
- **AI / LLM Engine:** Groq API (`openai/gpt-oss-120b` by default; set `GROQ_MODEL` to change it) for RAG clinical synthesis
- **Report Generation:** `fpdf2` for automated PDF dossier rendering
- **DevOps:** Dockerized with a **Python 3.12** base image for strict dependency management and absolute reproducibility.

## 🚀 Key Features
- **Stateless Architecture:** Protects PHI by operating entirely in-memory with zero persistent database storage.
- **Dynamic API Fetching:** Eliminates the need for massive local databases by pinging MyVariant.info in real-time using HGVS coordinates.
- **Evidence-grounded reports:** Reports list ClinVar germline and somatic classifications, gnomAD frequency and in-silico scores exactly as fetched; the LLM only summarises those fields.
- **Batch Processing Pipeline:** Automatically loops through entire VCF files to look up and summarise each variant, exporting results to CSV.
- **PDF Dossier Export:** Generates highly formatted, executive-ready PDF reports for individual variants.

## 🛠️ Run it

The app has two parts: an API (`api/main.py`, port 8000) and the Streamlit UI (port 8501).
Put your Groq key in `.streamlit/secrets.toml` as `GROQ_API_KEY = "..."`, or set the `GROQ_API_KEY` environment variable.

**With Docker**

```bash
git clone https://github.com/pratikbif26/CoreVariant.git
cd CoreVariant
docker compose up --build   # if port 8501 is taken: UI_PORT=8502 docker compose up --build
```

**Without Docker** (two terminals)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn api.main:app --port 8000
.venv/bin/streamlit run app.py
```

Then open http://localhost:8501. Tests: `.venv/bin/pytest`.
