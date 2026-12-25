
import hashlib
import os
import re
import streamlit as st
import pandas as pd
import requests
import time
from src.export import to_csv
from src.vcf_parser import SAMPLE_VCF
from src.pdf_exporter import generate_pdf_bytes

# --- 1. PAGE & THEME CONFIGURATION ---
st.set_page_config(
    page_title="CoreVariant | Variant Evidence Lookup",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Venice-AI / Claude Inspired CSS Injection
st.markdown("""
<style>
    /* Dark Theme Core */
    .stApp {
        background-color: #0B0F19;
        color: #E2E8F0;
    }
    
    /* Sidebar Styling */
    section[data-testid="stSidebar"] {
        background-color: #111827 !important;
        border-right: 1px solid #1F2937;
    }
    
    /* Cinematic Animation Keyframes */
    @keyframes cinematicReveal {
        0% { opacity: 0; filter: blur(12px); transform: translateY(20px); }
        100% { opacity: 1; filter: blur(0); transform: translateY(0); }
    }
    
    /* Hero Section Styling */
    .hero-container {
        text-align: center;
        padding: 3rem 0 2rem 0;
    }
    .hero-title {
        font-size: 4.5rem;
        font-weight: 800;
        background: linear-gradient(135deg, #FFFFFF 0%, #94A3B8 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        animation: cinematicReveal 1.2s cubic-bezier(0.2, 0.8, 0.2, 1) forwards;
        margin-bottom: 0.2rem;
        line-height: 1.1;
        letter-spacing: -0.04em;
    }
    .hero-subtitle {
        font-size: 1.25rem;
        color: #10B981;
        font-weight: 500;
        animation: cinematicReveal 1.2s cubic-bezier(0.2, 0.8, 0.2, 1) 0.3s forwards;
        opacity: 0; /* Start invisible for the delay */
        letter-spacing: 0.02em;
    }
    
    /* Center the Uploader */
    .uploader-container {
        display: flex;
        justify-content: center;
        margin-top: 1rem;
    }
    
    /* Primary Buttons (Venice Emerald Accent) */
    div.stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #10B981 0%, #059669 100%);
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        font-weight: 600;
        transition: all 0.2s ease;
    }
    div.stButton > button[kind="primary"]:hover {
        box-shadow: 0 0 15px rgba(16, 185, 129, 0.4);
        border: none;
    }
    
    /* Auth Badge */
    .auth-badge {
        background-color: rgba(16, 185, 129, 0.1);
        border: 1px solid #10B981;
        color: #34D399;
        padding: 10px 14px;
        border-radius: 6px;
        font-size: 0.85rem;
        font-weight: 600;
        margin-bottom: 1rem;
        display: flex;
        align-items: center;
        gap: 8px;
    }
</style>
""", unsafe_allow_html=True)

# --- 2. PERSISTENT SESSION STATE ---
if "groq_api_key" not in st.session_state:
    st.session_state["groq_api_key"] = ""
API_URL = os.getenv("API_URL", "http://localhost:8000")


def server_api_key():
    """Key from .streamlit/secrets.toml, else the environment, else empty."""
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except FileNotFoundError:  # no secrets file at all
        key = None
    return (key or os.getenv("GROQ_API_KEY") or "").strip()


SERVER_KEY = server_api_key()


def no_answer(status, message):
    evidence = {
        "status": status, "message": message, "gene": None, "classification": None,
        "review_status": None, "conflict": False, "submissions": [],
    }
    return {"evidence": evidence, "facts": None, "report": None, "error": None}

# --- 3. SIDEBAR AUTH & CONFIGURATION ---
with st.sidebar:
    st.title("⚡ CoreVariant")
    st.markdown("---")
    
    st.subheader("Authentication")
    st.caption("Optional: a Groq key is only needed for the AI summary.")
    
    if SERVER_KEY:
        st.markdown('<div class="auth-badge">🟢 Engine Authenticated & Ready</div>', unsafe_allow_html=True)
    # Check if API key is already saved in session memory
    elif st.session_state["groq_api_key"]:
        st.markdown(
            '<div class="auth-badge">🟢 Engine Authenticated & Ready</div>', 
            unsafe_allow_html=True
        )
        if st.button("Change Key", key="reset_key"):
            st.session_state["groq_api_key"] = ""
            st.rerun()
    else:
        input_key = st.text_input("Enter Groq API Key", type="password", help="Requires a valid Groq API key for LLM inference.")
        if st.button("Authenticate Engine", type="primary"):
            if input_key:
                st.session_state["groq_api_key"] = input_key.strip()
                st.success("Authenticated successfully!")
                time.sleep(0.5)
                st.rerun()
            else:
                st.error("Please paste a valid key.")
        st.markdown("[Get a free Groq Key](https://console.groq.com/keys)")

    st.markdown("---")
    assembly = st.selectbox(
        "Genome build", ["hg19", "hg38"], key="assembly",
        help="Must match your VCF. hg19 is GRCh37, hg38 is GRCh38."
    )

    st.markdown("---")
    st.caption("CoreVariant v2.0 | Architecture: MyVariant.info + Groq")

# --- 4. MAIN DASHBOARD UI (ANIMATED HERO) ---
st.markdown('''
<div class="hero-container">
    <div class="hero-title">CoreVariant</div>
    <div class="hero-subtitle">ClinVar evidence for the variants in your VCF.</div>
</div>
''', unsafe_allow_html=True)

st.caption("Research use only. Not for diagnosis or treatment decisions.")
st.markdown("<br>", unsafe_allow_html=True)

# Center the file uploader using Streamlit columns
col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    uploaded_vcf = st.file_uploader("Drop your VCF file to begin", type=["vcf"])

st.markdown("<br>", unsafe_allow_html=True)

# --- 5. DATA PIPELINE UI ---
NO_ANSWER = "Lookup failed: no answer from the API. This says nothing about the variant."


def interpret(row):
    """Ask the API about one row. The API enforces the AI report limit."""
    key = SERVER_KEY or st.session_state["groq_api_key"]
    body = {
        "chrom": row["CHROM"], "pos": row["POS"], "ref": row["REF"], "alt": row["ALT"],
        "assembly": assembly, "variant_id": row["LABEL"],
    }
    try:
        response = requests.post(
            f"{API_URL}/interpret", json=body,
            headers={"X-Groq-Api-Key": key} if key else {}, timeout=180,
        )
        if response.status_code == 422:
            return no_answer("unsupported", "The API rejected this row. Check its CHROM and POS.")
        if response.status_code != 200:
            raise requests.HTTPError(f"HTTP {response.status_code}")
        return response.json()
    except (requests.RequestException, ValueError):
        return no_answer("lookup_failed", NO_ANSWER)


def parse(content, sample=None):
    """Ask the API to read the file. Shows the reason and stops the page if it cannot be used."""
    try:
        response = requests.post(
            f"{API_URL}/parse", data=content, params={"sample": sample} if sample else {}, timeout=30
        )
        answer = response.json()
    except (requests.RequestException, ValueError):
        st.error("The API did not answer, so the file could not be read. Check that it is running.")
        st.stop()
    if response.status_code != 200:
        st.error(answer.get("detail", "The file could not be read."))
        st.stop()
    return answer


def show_report(label, answer):
    data, report = answer["evidence"], answer["report"]
    if data["status"] == "lookup_failed":
        st.error(data["message"])
        return
    if data["status"] != "found":
        st.warning(data["message"])
        return
    if data["message"]:
        st.info(data["message"])
    if data["conflict"]:
        st.warning("ClinVar submissions disagree. Check each one below.")
    if answer["error"]:
        st.error(answer["error"])
    elif not report:
        st.info("No Groq key: showing the database facts without an AI summary.")
    st.subheader(f"📄 Variant Evidence Report: {label}")
    with st.container(border=True):
        st.markdown(report or answer["facts"])
    if data["submissions"]:
        st.dataframe(pd.DataFrame(data["submissions"]).fillna("not available"), width="stretch")
    if not answer["error"]:  # no PDF export after a failed report
        st.download_button(
            label="📥 Export Report (PDF)",
            data=generate_pdf_bytes(
                report or answer["facts"], label, data["gene"] or "not available",
                data["classification"] or "not available",
            ),
            file_name=re.sub(r"[^A-Za-z0-9._-]+", "_", f"CoreVariant_{label}")[:100] + ".pdf",
            mime="application/pdf",
            type="primary",
        )


def use_sample():
    st.session_state["use_sample"] = True
    st.session_state["assembly"] = "hg19"  # the sample positions are GRCh37


with col2:
    st.button("Try sample data", key="btn_sample", on_click=use_sample)

content = None
if uploaded_vcf is not None:
    st.session_state["use_sample"] = False
    content = uploaded_vcf.getvalue()
elif st.session_state.get("use_sample"):
    content = SAMPLE_VCF.encode()
    st.info("Sample data: public ClinVar variants with made-up genotypes.")

if content is None:
    st.session_state.pop("context", None)
else:
    digest = hashlib.sha256(content).hexdigest()
    parsed = parse(content)
    if parsed["needs_sample"]:
        sample = st.selectbox(
            "This file has several samples. Which one should be used?",
            parsed["samples"], index=None, key=f"sample_{digest}",
        )
        if sample is None:
            st.stop()
        parsed = parse(content, sample)

    # Results stay on screen until the file, build or sample changes.
    context = (digest, assembly, parsed["sample"])
    if st.session_state.get("context") != context:
        st.session_state.update(context=context, single=None, batch=None)

    if parsed["build"] and parsed["build"] != assembly:
        st.warning(f"This VCF header says {parsed['build']}, but {assembly} is selected in the sidebar.")
    if parsed["skipped"]:
        st.info(f"Skipped {parsed['skipped']} variant(s) that sample {parsed['sample']} does not carry.")
    if parsed["unreadable"]:
        st.warning(f"{parsed['unreadable']} line(s) could not be read and are not in the list below.")
    if not parsed["variants"]:
        st.warning("There are no variants to look up in this file for the chosen sample.")
        st.stop()

    df_variants = pd.DataFrame(parsed["variants"])
    st.divider()
    st.subheader("Detected Loci")
    st.dataframe(df_variants, width="stretch")

    tab1, tab2 = st.tabs(["Single Locus Query", "Batch Pipeline"])

    # --- TAB 1: SINGLE QUERY ---
    with tab1:
        st.markdown("#### Analyze Individual Locus")
        selected_variant = st.selectbox("Select variant:", df_variants["LABEL"].tolist())

        if st.button("Generate Report", type="primary", key="btn_single"):
            with st.spinner(f"Retrieving global database evidence for {selected_variant}..."):
                row = df_variants[df_variants["LABEL"] == selected_variant].iloc[0]
                st.session_state["single"] = (selected_variant, interpret(row))
        if st.session_state["single"]:
            show_report(*st.session_state["single"])

    # --- TAB 2: BATCH PIPELINE ---
    with tab2:
        st.markdown("#### Batch Process Entire VCF")
        st.markdown("Automatically query global databases and generate structured summaries for all detected loci.")

        if st.button("Run Batch Pipeline", type="primary", key="btn_batch"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            batch_results = []
            report_errors = []
            total_variants = len(df_variants)
            has_key = bool(SERVER_KEY or st.session_state["groq_api_key"])

            for i, row in df_variants.iterrows():
                status_text.text(f"Analyzing {row['LABEL']} ({i+1}/{total_variants})...")
                answer = interpret(row)
                data = answer["evidence"]
                summary = data["message"]
                if data["status"] == "found":
                    missing = "report failed" if has_key else "no Groq key"
                    summary = answer["report"] or f"not available ({missing})"
                    if answer["error"] and answer["error"] not in report_errors:
                        report_errors.append(answer["error"])

                batch_results.append({
                    "Variant": row["LABEL"],
                    "Genotype": row["GENOTYPE"],
                    "Status": data["status"].replace("_", " "),
                    "Gene": data["gene"] or "not available",
                    "Germline classification": data["classification"] or "not available",
                    "Review status": data["review_status"] or "not available",
                    "Somatic clinical impact": data.get("somatic_impact") or "not available",
                    "Oncogenicity": data.get("oncogenicity") or "not available",
                    "Summary": summary
                })
                progress_bar.progress((i + 1) / total_variants)

            status_text.text("✅ CoreVariant Batch Execution Complete!")
            st.session_state["batch"] = (batch_results, report_errors)

        if st.session_state["batch"]:
            batch_results, report_errors = st.session_state["batch"]
            for message in report_errors:
                st.error(message)
            st.dataframe(pd.DataFrame(batch_results), width="stretch")
            st.download_button(
                label="📥 Export Batch Summary (CSV)",
                data=to_csv(batch_results).encode("utf-8"),
                file_name="CoreVariant_Batch_Summary.csv",
                mime="text/csv",
                type="primary"
            )
