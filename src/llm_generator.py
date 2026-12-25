import os

from groq import Groq


class ReportError(Exception):
    """A report could not be generated. The message is safe to show to the user."""


def generate_acmg_report(variant_id, retrieved_data, api_key):
    """Synthesizes deep genomic context into an exhaustive ACMG dossier using the Groq model."""
    if not api_key:
        raise ReportError("Groq API key is missing. Please authenticate in the sidebar.")
        
    try:
        client = Groq(api_key=api_key)
        
        system_prompt = (
            "You are a Senior Board-Certified Clinical Genomicist leading the CoreVariant AI engine. "
            "Draft an exhaustive, high-rigor ACMG Clinical Interpretation Report for the target variant. "
            "You MUST synthesize molecular mechanisms, protein structural impact, clinical significance, "
            "ACMG/AMP evidence criteria tags (e.g., PVS1, PS1, PM2, PP3), and actionable therapeutic insights. "
            "Maintain an authoritative, concise medical genetics tone."
        )
        
        # Every submission would blow the token budget; the aggregate call is enough here.
        facts = "\n".join(
            f"- {name}: {'not available' if value is None else value}"
            for name, value in retrieved_data.items() if name != "submissions"
        )
        
        user_prompt = (
            f"### TARGET VARIANT METADATA\n"
            f"- Variant HGVS ID: {variant_id}\n"
            f"- Live Retrieved Evidence:\n{facts}\n\n"
            f"### REQUIRED STRUCTURE\n"
            f"Format your response in crisp Markdown using these exact headers:\n\n"
            f"## 1. Executive Summary & ACMG Criteria\n"
            f"- State formal classification (Pathogenic / Likely Pathogenic / VUS / Benign).\n"
            f"- List applicable ACMG evidence codes (e.g., **PVS1**, **PS1**, **PM2**, **PP3**) with short justifications.\n\n"
            f"## 2. Molecular Mechanism & Structural Impact\n"
            f"- Detail domain disruption, catalytic site alterations, frameshifts, or conformational shifts.\n\n"
            f"## 3. Clinical Phenotype & Disease Spectrum\n"
            f"- Outline associated syndromes, inheritance pattern, penetrance, and disease spectrum.\n\n"
            f"## 4. Therapeutic & Actionable Insights\n"
            f"- Identify targeted therapies, clinical trial indications, FDA-approved drugs, or management protocols.\n\n"
            f"## 5. Database Evidence & Literature Summary\n"
            f"- Synthesize ClinVar, dbSNP, and genomic literature citations."
        )
        
        chat_completion = client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=0.1
        )
        
        report = chat_completion.choices[0].message.content
        
    except Exception as e:
        # Never let the key reach the screen through an error message.
        raise ReportError(f"Groq request failed: {str(e).replace(api_key, '[key]')}") from e

    if not report:
        raise ReportError("Groq returned an empty report.")
    return report
