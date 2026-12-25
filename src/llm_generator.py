"""Evidence report: the facts are written by code, the LLM only restates them."""
import os
import re
import unicodedata
from collections import Counter

from groq import APIConnectionError, APIStatusError, AuthenticationError, Groq, RateLimitError

SYSTEM_PROMPT = (
    "You write a short plain-English summary (at most 120 words, one paragraph, no headings, lists or tables) "
    "of the database fields you are given. Use only those fields. Add nothing that is not in them and "
    "interpret nothing. Copy classifications, numbers and IDs exactly as written, and say whether a "
    "classification is germline or somatic. Never give a classification of your own. "
    "If a field says not available, say it is not available."
)

CLAIMS = [
    r"\b(?:likely )?(?:pathogenic|benign|oncogenic)\b",
    r"\buncertain significance\b|\bvus\b",
    r"\btier (?:iv|i{1,3})\b",
    r"\b(?:rcv|scv|vcv|rs)\d+\b",
    r"\bpmid\b",
    r"\b(?:pvs1|ps[1-4]|pm[1-6]|pp[1-5]|ba1|bs[1-4]|bp[1-7])\b",
    r"\d+(?:\.\d+)?",
]
# A missing frequency is not evidence of rarity, so the model may not use these words at all.
NEVER = r"\b(?:absent|absence|rare|rarity|novel|unobserved|not observed|never observed|not seen)\b"


class ReportError(Exception):
    """A report could not be generated. The message is safe to show to the user."""


def format_facts(variant_id, evidence):
    """The report sections written from fetched fields only."""
    def value(key):
        found = evidence.get(key)
        return "not available" if found is None else found

    def external(key):
        if evidence.get(key) is not None:
            return evidence[key]
        if evidence.get("myvariant_status") == "failed":
            return "not available (lookup failed)"
        if evidence.get("myvariant_status") == "not_found":
            return f"not available (no MyVariant.info record under {value('hgvs')})"
        return "not available"

    build = {"hg19": "hg19 (GRCh37)", "hg38": "hg38 (GRCh38)"}.get(evidence.get("assembly"), "not available")
    submissions = evidence.get("submissions") or []
    calls = Counter(s.get("classification") or "no germline classification" for s in submissions)

    sections = {
        "Variant": [
            ("Variant", variant_id), ("Genome build", build), ("Gene", value("gene")),
            ("ClinVar accession", value("accession")),
        ],
        "ClinVar germline classification": [
            ("Classification", value("classification")), ("Review status", value("review_status")),
            ("Breakdown", value("explanation")),
            ("Submissions disagree", "yes" if evidence.get("conflict") else "no" if submissions else "not available"),
        ],
        "ClinVar somatic classification (tumour)": [
            ("Clinical impact", value("somatic_impact")),
            ("Clinical impact review status", value("somatic_impact_review_status")),
            ("Oncogenicity", value("oncogenicity")),
            ("Oncogenicity review status", value("oncogenicity_review_status")),
        ],
        "Population frequency (gnomAD, via MyVariant.info)": [
            ("gnomAD genome allele frequency", external("gnomad_genome_af")),
            ("gnomAD exome allele frequency", external("gnomad_exome_af")),
        ],
        "In-silico predictions (via MyVariant.info)": [
            ("CADD phred", external("cadd_phred")), ("REVEL", external("revel")),
            ("SIFT", external("sift")), ("PolyPhen-2", external("polyphen")),
        ],
        "ClinVar submissions": [
            ("Total", len(submissions)),
            *calls.most_common(),
            ("Note", "includes submissions ClinVar leaves out of its breakdown"),
        ],
    }
    return "\n\n".join(
        f"## {title}\n" + "\n".join(f"- {label}: {content}" for label, content in lines)
        for title, lines in sections.items()
    )


def _plain(text):
    """Typographic dashes and spaces to ASCII, so the PDF cannot silently drop them."""
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return "".join(" " if unicodedata.category(c) == "Zs" else c for c in text).replace("**", "")


def _untraceable(summary, facts):
    """Claims in the summary that the facts do not contain."""
    summary, facts = summary.lower(), facts.lower()
    bad = re.findall(NEVER, summary)
    for pattern in CLAIMS:
        known = set(re.findall(pattern, facts))
        bad += [claim for claim in re.findall(pattern, summary) if claim not in known]
    return sorted(set(bad))


def build_report(variant_id, evidence, api_key):
    """Facts plus an LLM summary of them. Raises ReportError if the LLM cannot be used."""
    if not api_key:
        raise ReportError("Groq API key is missing. Please authenticate in the sidebar.")
    facts = format_facts(variant_id, evidence)

    try:
        completion = Groq(api_key=api_key).chat.completions.create(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": facts},
            ],
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=0.1,
        )
        summary = completion.choices[0].message.content
    except RateLimitError as e:
        raise ReportError("Groq's rate limit was reached. Wait a minute and try again.") from e
    except AuthenticationError as e:
        raise ReportError("Groq rejected the API key. Check the key and try again.") from e
    except APIConnectionError as e:
        raise ReportError("Could not reach Groq. Check your internet connection and try again.") from e
    except APIStatusError as e:
        raise ReportError(f"Groq could not write the summary (HTTP {e.status_code}). Try again later.") from e
    except Exception as e:
        # Never let the key reach the screen through an error message.
        raise ReportError(f"Groq request failed: {str(e).replace(api_key, '[key]')}") from e

    if not summary:
        raise ReportError("Groq returned an empty report.")
    summary = _plain(summary.strip())
    bad = _untraceable(summary, facts)
    if bad:
        summary = f"Summary withheld: it used wording not found in the fields above ({', '.join(bad)})."
    return f"{facts}\n\n## Summary (AI-generated)\n{summary}"
