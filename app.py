
import os
import re
import streamlit as st
import pandas as pd
import requests
import time
from src.vcf_parser import detect_build, parse_uploaded_vcf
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
if "report_requests" not in st.session_state:
    st.session_state["report_requests"] = 0

# Protects the Groq quota. A page reload starts a new session.
MAX_REPORTS_PER_SESSION = 20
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
def interpret(row):
    """Ask the API about one row. The key is only sent while the session is under its limit."""
    limited = st.session_state["report_requests"] >= MAX_REPORTS_PER_SESSION
    key = SERVER_KEY or st.session_state["groq_api_key"]
    body = {
        "chrom": row["CHROM"], "pos": row["POS"], "ref": row["REF"], "alt": row["ALT"],
        "assembly": assembly, "variant_id": row["LABEL"],
    }
    try:
        response = requests.post(
            f"{API_URL}/interpret", json=body,
            headers={} if limited else {"X-Groq-Api-Key": key}, timeout=180,
        )
        if response.status_code == 422:
            return no_answer("unsupported", "The API rejected this row. Check its CHROM and POS.")
        if response.status_code != 200:
            raise requests.HTTPError(f"HTTP {response.status_code}")
        answer = response.json()
    except (requests.RequestException, ValueError) as e:
        return no_answer("lookup_failed", f"Lookup failed: no answer from the API ({type(e).__name__}). "
                                          "This says nothing about the variant.")

    if answer["evidence"]["status"] == "found":
        if limited:
            answer["error"] = f"Session limit of {MAX_REPORTS_PER_SESSION} report requests reached."
        else:
            st.session_state["report_requests"] += 1
    return answer


if uploaded_vcf is not None:
    df_variants = parse_uploaded_vcf(uploaded_vcf)
    
    if not df_variants.empty:
        header_build = detect_build(uploaded_vcf.getvalue().decode("utf-8"))
        if header_build and header_build != assembly:
            st.warning(f"This VCF header says {header_build}, but {assembly} is selected in the sidebar.")

        st.divider()
        st.subheader("Detected Loci")
        st.dataframe(df_variants, width="stretch")
        
        tab1, tab2 = st.tabs(["Single Locus Query", "Batch Pipeline"])
        
        # --- TAB 1: SINGLE QUERY ---
        with tab1:
            st.markdown("#### Analyze Individual Locus")
            selected_variant = st.selectbox("Select variant:", df_variants["LABEL"].tolist())
            
            if st.button("Generate Report", type="primary", key="btn_single"):
                if not (SERVER_KEY or st.session_state["groq_api_key"]):
                    st.error("⚠️ Please authenticate your Groq API Key in the sidebar first.")
                else:
                    with st.spinner(f"Retrieving global database evidence for {selected_variant}..."):
                        answer = interpret(df_variants[df_variants["LABEL"] == selected_variant].iloc[0])
                        data, llm_report = answer["evidence"], answer["report"]
                        if data["status"] == "found":
                            if data["message"]:
                                st.info(data["message"])
                            if data["conflict"]:
                                st.warning("ClinVar submissions disagree. Check each one below.")
                            if answer["error"]:
                                st.error(answer["error"])
                            st.subheader("📄 Variant Evidence Report")
                            with st.container(border=True):
                                st.markdown(llm_report or answer["facts"])
                            if data["submissions"]:
                                st.dataframe(
                                    pd.DataFrame(data["submissions"]).fillna("not available"),
                                    width="stretch",
                                )
                        elif data["status"] == "lookup_failed":
                            st.error(data["message"])
                        else:
                            st.warning(data["message"])

                        if llm_report:
                            gene = data["gene"] or "not available"
                            pdf_bytes = generate_pdf_bytes(
                                llm_report, selected_variant, gene, data["classification"] or "not available"
                            )
                            
                            st.download_button(
                                label="📥 Export Report (PDF)",
                                data=pdf_bytes,
                                file_name=re.sub(r"[^A-Za-z0-9._-]+", "_", f"CoreVariant_{selected_variant}")[:100] + ".pdf",
                                mime="application/pdf",
                                type="primary"
                            )

        # --- TAB 2: BATCH PIPELINE ---
        with tab2:
            st.markdown("#### Batch Process Entire VCF")
            st.markdown("Automatically query global databases and generate structured summaries for all detected loci.")
            
            if st.button("Run Batch Pipeline", type="primary", key="btn_batch"):
                if not (SERVER_KEY or st.session_state["groq_api_key"]):
                    st.error("⚠️ Please authenticate your Groq API Key in the sidebar first.")
                else:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    batch_results = []
                    report_errors = set()
                    total_variants = len(df_variants)
                    
                    for i, row in df_variants.iterrows():
                        status_text.text(f"Analyzing {row['LABEL']} ({i+1}/{total_variants})...")
                        answer = interpret(row)
                        data = answer["evidence"]
                        summary = data["message"]
                        if data["status"] == "found":
                            summary = answer["report"] or "not available (report failed)"
                            if answer["error"]:
                                report_errors.add(answer["error"])
                            
                        batch_results.append({
                            "Variant": row["LABEL"],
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
                    for message in report_errors:
                        st.error(message)
                    
                    df_batch = pd.DataFrame(batch_results)
                    st.dataframe(df_batch, width="stretch")
                    
                    csv_data = df_batch.to_csv(index=False).encode('utf-8')
                    st.download_button(
                        label="📥 Export Batch Summary (CSV)",
                        data=csv_data,
                        file_name="CoreVariant_Batch_Summary.csv",
                        mime="text/csv",
                        type="primary"
                    )
    else:
        st.error("Could not parse variants. Please ensure this is a valid VCF format.")
