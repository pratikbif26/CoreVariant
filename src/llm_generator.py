"""Evidence report: the facts are written by code, the LLM only restates them."""
import json
import os
import re
import unicodedata
from collections import Counter

from groq import APIConnectionError, APIStatusError, AuthenticationError, Groq, RateLimitError

from src.plain import condition_list, evidence_pack, frequency_words, glossary, submission_counts

HEADINGS = {
    "in_short": "In short",
    "gene_and_change": "The gene and the change",
    "germline": "Inherited (germline) evidence",
    "somatic": "Tumour (somatic) evidence",
    "frequency_and_predictions": "How common it is, and what the prediction scores suggest",
    "uncertain_or_missing": "What is uncertain or missing",
}

SYSTEM_PROMPT = (
    "You explain one genetic variant to a biology graduate who has never heard of it. Do not repeat the "
    "data as a list: explain what it means. Write 200 to 300 words in total, in short plain sentences. "
    "Explain each technical term once, the first time you use it, using the meanings supplied. "
    "Reply with one JSON object with exactly these string keys:\n"
    "in_short: exactly 2 sentences with the main finding.\n"
    "gene_and_change: what the gene does and what this change does to it.\n"
    "germline: what labs concluded about the inherited form, and whether they agree.\n"
    "somatic: what is recorded for tumours.\n"
    "frequency_and_predictions: how common it is and what the prediction scores suggest. Say that scores "
    "are supporting evidence, not proof.\n"
    "uncertain_or_missing: what is uncertain or not available.\n"
    "Rules. Use only the supplied data, and nothing you know from elsewhere. If a section has no data, say "
    "so in one sentence. Do not pad. Copy classifications, numbers and condition names exactly. Never give "
    "a classification of your own. Never say or guess why labs disagree. Give no advice about treatment or "
    "what anyone should do. About what the change does to the protein, say only what consequence_means "
    "says: not whether activity goes up, down or is lost. A listed condition is what the variant was "
    "assessed for, not proof of a link: say 'assessed for', and name at most 3. Write each frequency "
    "phrase whole, ending in the word alleles. Do not grade a score yourself or say how a tool works: "
    "give its number and the supplied meaning. Do not count or total the submissions; that is added separately. Do not write "
    "field names, database accessions or long decimals. Never call a variant rare, novel or absent: give "
    "the frequency phrase as supplied. A missing value is not evidence of anything."
)

# Wording that may appear only if the supplied data has it too.
CLAIMS = [
    r"\b(?:likely )?(?:pathogenic|benign|oncogenic)\b",
    r"\buncertain significance\b|\bvus\b",
    r"\btier (?:iv|i{1,3})\b",
    r"\brs\d+\b",
    r"\bpmid\b",
    r"\b(?:pvs1|ps[1-4]|pm[1-6]|pp[1-5]|ba1|bs[1-4]|bp[1-7])\b",
    r"\d+(?:\.\d+)?",
    r"\b(?:(?:hyper|in)?activat\w+|non-?functional|(?:loss|gain)[- ]of[- ]function|disrupt\w*|impair\w*|scrambl\w*|moderate\w*)\b",
]
NUMBER_WORDS = ("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                "sixteen seventeen eighteen nineteen twenty").split()
# Never allowed: rarity claims, advice, accessions, long decimals, raw field names.
NEVER = (r"\b(?:absent|absence|rare|rarity|novel|unobserved|not observed|never observed|not seen"
         r"|uncommon|infrequent\w*|occasional\w*|seldom)\b"
         r"|\b(?:recommend\w*|should|consult|prescri\w*|treat(?:ed|ment|ments|ing|s)?|therap\w*)\b"
         r"|\b(?:rcv|scv|vcv)\d+\b|\d+\.\d{4,}|\w+_\w+")
# A sentence about disagreement may not offer a reason for it.
WHY = r"\b(?:because|due to|reflect\w*|explain\w*|may be|might be|probably|likely)\b"


class ReportError(Exception):
    """A report could not be generated. The message is safe to show to the user."""


class SummaryWithheld(Exception):
    """The AI answered twice and failed the fact check twice. The facts are still good."""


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
    words = {key: frequency_words(evidence.get(key)) for key in ("gnomad_genome_af", "gnomad_exome_af")}
    spellings = Counter(s.get("classification") or "no germline classification" for s in submissions)
    calls, shown = Counter(), {}
    # Labels that differ only by capitals are one label, written the most common way.
    for label, count in sorted(spellings.items(), key=lambda item: (-item[1], item[0])):
        calls[shown.setdefault(label.casefold(), label)] += count

    sections = {
        "Variant": [
            ("Variant", variant_id), ("Genome build", build), ("Gene", value("gene")),
            ("ClinVar accession", value("accession")),
        ],
        "Gene (NCBI Gene)": [("Full name", value("gene_name")), ("Summary", " ".join(str(value("gene_summary")).split()))],
        "The change (ClinVar, MANE Select transcript)": [
            ("Protein change", value("protein_change")), ("Consequence", value("consequence")),
        ],
        "ClinVar germline classification": [
            ("Classification", value("classification")), ("Review status", value("review_status")),
            ("Breakdown", value("explanation")),
            ("Submissions disagree", "yes" if evidence.get("conflict") else "no" if submissions else "not available"),
            ("Conditions in submissions", condition_list(evidence.get("germline_conditions")) or "not available"),
        ],
        "ClinVar somatic classification (tumour)": [
            ("Clinical impact", value("somatic_impact")),
            ("Clinical impact review status", value("somatic_impact_review_status")),
            ("Oncogenicity", value("oncogenicity")),
            ("Oncogenicity review status", value("oncogenicity_review_status")),
            ("Conditions in submissions", condition_list(evidence.get("somatic_conditions")) or "not available"),
        ],
        "Population frequency (gnomAD, via MyVariant.info)": [
            (label, f"{external(key)} ({words[key]})" if words[key] else external(key))
            for label, key in (("gnomAD genome allele frequency", "gnomad_genome_af"),
                               ("gnomAD exome allele frequency", "gnomad_exome_af"))
        ],
        "In-silico predictions (via MyVariant.info)": [
            ("CADD phred", external("cadd_phred")), ("REVEL", external("revel")),
            ("SIFT", external("sift")), ("PolyPhen-2", external("polyphen")),
        ],
        "ClinVar submissions": [
            ("Total", len(submissions)),
            *calls.most_common(),
            ("Why totals differ", submission_counts(submissions) or "no submissions"),
        ],
    }
    terms = glossary(evidence)
    if terms:
        sections["What the terms mean"] = [(term, f"{meaning}. Source: {source}") for term, meaning, source in terms]
    return "\n\n".join(
        f"## {title}\n" + "\n".join(f"- {label}: {content}" for label, content in lines)
        for title, lines in sections.items()
    )


def _plain(text):
    """Typographic dashes and spaces to ASCII, so the PDF cannot silently drop them."""
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return "".join(" " if unicodedata.category(c) == "Zs" else c for c in text).replace("**", "")


def _untraceable(sections, pack):
    """What the summary says that the supplied data does not."""
    def flat(text):
        return re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())

    known_text = flat(json.dumps(pack, ensure_ascii=False))
    text = flat(" ".join(sections.values()))
    bad = [match.group(0) for match in re.finditer(NEVER, text)]
    for pattern in CLAIMS:
        known = set(re.findall(pattern, known_text))
        bad += [claim for claim in re.findall(pattern, text) if claim not in known]
    bad += [f"{claim} without 'alleles'" for claim in re.findall(r"\b1 in \d+\b(?! alleles)", text)]
    bad += [w for w in NUMBER_WORDS if re.search(rf"\b{w}\b", text)
            and not re.search(rf"\b(?:{w}|{NUMBER_WORDS.index(w) + 2})\b", known_text)]
    bad += [f"a reason for disagreement ({sentence.strip()[:60]})" for sentence in re.split(r"(?<=[.!?])\s+", text)
            if re.search(r"disagree|conflict|differ", sentence) and re.search(WHY, re.sub(r"likely (?:pathogenic|benign|oncogenic)", "", sentence))]
    return sorted(set(bad))


def _sections(reply):
    """The six texts from the model's JSON, or None if it is not the shape asked for."""
    try:
        data = json.loads(reply or "")
        sections = {key: _plain(" ".join(data[key].split())) for key in HEADINGS}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return sections if all(sections.values()) else None


def _ask(api_key, pack):
    try:
        completion = Groq(api_key=api_key).chat.completions.create(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(pack, ensure_ascii=False)},
            ],
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        return completion.choices[0].message.content
    except RateLimitError as e:
        raise ReportError("Groq's rate limit was reached. Wait a minute and try again.") from e
    except AuthenticationError as e:
        raise ReportError("Groq rejected the API key. Check the key and try again.") from e
    except APIConnectionError as e:
        raise ReportError("Could not reach Groq. Check your internet connection and try again.") from e
    except APIStatusError as e:
        # Groq answers 400 when the model's reply is not valid JSON. That counts as a bad answer.
        if e.status_code == 400 and "json" in str(e).lower():
            return None
        raise ReportError(f"Groq could not write the summary (HTTP {e.status_code}). Try again later.") from e
    except Exception as e:
        # Never let the key reach the screen through an error message.
        raise ReportError(f"Groq request failed: {str(e).replace(api_key, '[key]')}") from e


def build_report(variant_id, evidence, api_key):
    """Facts plus a checked AI explanation of them. Raises ReportError or SummaryWithheld."""
    if not api_key:
        raise ReportError("Groq API key is missing. Please authenticate in the sidebar.")
    pack = evidence_pack(evidence)
    for attempt in range(2):
        sections = _sections(_ask(api_key, pack))
        bad = _untraceable(sections, pack) if sections else ["the reply was not in the format asked for"]
        if not bad:
            break
        print(f"Summary attempt {attempt + 1} failed the check: {bad}", flush=True)
    else:
        raise SummaryWithheld("No AI summary is shown: it failed the fact check twice. The facts are complete without it.")

    counts = submission_counts(evidence.get("submissions") or [])
    if counts:
        sections["germline"] += " " + counts
    summary = "\n".join(f"### {HEADINGS[key]}\n{sections[key]}" for key in HEADINGS)
    return f"{format_facts(variant_id, evidence)}\n\n## Summary (AI-generated)\n{summary}"
