"""Plain words for fetched values, worked out by code. Nothing here comes from the AI."""

RICHARDS = "Richards et al. 2015, Genet Med (PMC4544753)"
LI = "Li et al. 2017, J Mol Diagn (PMC5707196)"
HORAK = "Horak et al. 2022, Genet Med (PMC9081216)"
REVIEW = "ClinVar review status, https://www.ncbi.nlm.nih.gov/clinvar/docs/review_status/"
CADD = "CADD, https://cadd.gs.washington.edu/info"
REVEL = "REVEL, https://sites.google.com/site/revelgenomics/about"
SIFT = "SIFT, Ng and Henikoff 2003, Nucleic Acids Res (PMC168916)"
POLYPHEN = "PolyPhen-2, Adzhubei et al. 2010, Nat Methods (doi:10.1038/nmeth0410-248)"
SO = "Sequence Ontology, http://www.sequenceontology.org"

# Matched on the exact ClinVar value, lower-cased. A value not listed here gets no gloss.
REVIEW_STATUS = {
    "practice guideline": "a professional practice guideline has classified it, ClinVar's highest level",
    "reviewed by expert panel": "a recognised expert panel has reviewed it",
    "criteria provided, multiple submitters, no conflicts":
        "several submitters gave their criteria and they agree",
    "criteria provided, conflicting classifications": "submitters gave their criteria but do not agree",
    "criteria provided, conflicting interpretations": "submitters gave their criteria but do not agree",
    "criteria provided, multiple submitters": "several submitters gave their criteria",
    "criteria provided, single submitter": "one submitter gave their criteria",
    "no assertion criteria provided": "the submitter did not say what criteria were used",
}
TIERS = {
    "tier i": "strong clinical significance in cancer",
    "tier ii": "potential clinical significance in cancer",
    "tier iii": "unknown clinical significance in cancer",
    "tier iv": "benign or likely benign",
}
ONCOGENICITY = {
    "oncogenic": "there is evidence that the change helps cause cancer",
    "likely oncogenic": "the change probably helps cause cancer",
    "uncertain significance": "it is not known whether the change helps cause cancer",
    "likely benign": "the change probably does not drive cancer",
    "benign": "the change does not drive cancer",
}
TERMS = {
    "conflicting classifications of pathogenicity": "submitters disagree on whether it is disease-causing",
    "pathogenic": "disease-causing",
    "likely pathogenic": "probably disease-causing (meant as more than 90% certain)",
    "uncertain significance": "there is not enough evidence to say either way",
    "likely benign": "probably harmless (meant as more than 90% certain)",
    "benign": "not disease-causing",
}
CONSEQUENCES = {
    "missense variant": "one amino acid in the protein is swapped for another",
    "synonymous variant": "the DNA changes but the amino acid stays the same",
    "nonsense": "the protein is cut short by an early stop signal",
    "frameshift variant": "the reading frame shifts, so the protein is read wrongly from this point",
    "inframe_deletion": "amino acids are removed and the reading frame is kept",
    "inframe_insertion": "amino acids are added and the reading frame is kept",
    "splice donor variant": "a signal for cutting and joining the gene's message is changed",
    "splice acceptor variant": "a signal for cutting and joining the gene's message is changed",
    "intron variant": "the change is in a stretch that is cut out before the protein is made",
}
SIFT_CODES = {"D": "predicted to damage the protein", "T": "predicted to be tolerated"}
POLYPHEN_CODES = {"D": "probably damaging", "P": "possibly damaging", "B": "benign"}


def frequency_words(value):
    """3.97994e-06 -> "about 1 in 251,000 alleles". None if there is no number."""
    try:
        frequency = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 < frequency <= 1:
        return "reported as 0 in this data set" if frequency == 0 else None
    return f"about 1 in {int(float(f'{1 / frequency:.3g}')):,} alleles"


def _codes(value, table):
    """"D, T" -> the meaning of each letter once."""
    words = [table[c] for c in dict.fromkeys(str(value).replace(" ", "").split(",")) if c in table]
    return " / ".join(words) or None


def scores(evidence):
    """The prediction scores that exist, each with its meaning."""
    found = []
    if evidence.get("cadd_phred") is not None:
        phred = max(float(v) for v in str(evidence["cadd_phred"]).split(","))
        rank = ("in the top 0.1%" if phred >= 30 else "in the top 1%" if phred >= 20
                else "in the top 10%" if phred >= 10 else "outside the top 10%")
        found.append({"name": "CADD", "result": f"{round(phred, 1):g}", "source": CADD,
                      "meaning": f"ranks {rank} of all possible single-letter changes by predicted harm"})
    if evidence.get("revel") is not None:
        value = max(float(v) for v in str(evidence["revel"]).split(","))
        found.append({"name": "REVEL", "result": f"{value:.2g}", "source": REVEL,
                      "meaning": "runs from 0 to 1; higher means more likely to be disease-causing"})
    for key, name, table, source in (("sift", "SIFT", SIFT_CODES, SIFT),
                                     ("polyphen", "PolyPhen-2", POLYPHEN_CODES, POLYPHEN)):
        meaning = evidence.get(key) is not None and _codes(evidence[key], table)
        if meaning:
            found.append({"name": name, "result": meaning, "source": source,
                          "meaning": "a computer prediction from the protein change"})
    return found


def _lookup(table, value):
    return table.get(str(value or "").lower())


def tier_meaning(impact):
    return _lookup(TIERS, str(impact or "").split(" - ")[0])


def glossary(evidence):
    """(term, meaning, source) for each coded value this variant actually has."""
    entries = []
    for value, table, source in (
        (evidence.get("classification"), TERMS, RICHARDS),
        (evidence.get("review_status"), REVIEW_STATUS, REVIEW),
        (evidence.get("oncogenicity"), ONCOGENICITY, HORAK),
        (evidence.get("consequence"), CONSEQUENCES, SO),
    ):
        meaning = _lookup(table, value)
        if meaning:
            entries.append((str(value), meaning, source))
    if tier_meaning(evidence.get("somatic_impact")):
        entries.append((evidence["somatic_impact"], tier_meaning(evidence["somatic_impact"]), LI))
    entries += [(f"{s['name']} {s['result']}", s["meaning"], s["source"]) for s in scores(evidence)]
    return entries


def submission_counts(submissions):
    """One sentence on how many submissions there are and why ClinVar's breakdown has fewer."""
    total = len(submissions)
    if not total:
        return None
    if not any("contributes" in s for s in submissions):
        return f"ClinVar holds {total} submissions for this variant."
    counted = [s for s in submissions if s.get("contributes")]
    def count(number):
        return f"{number} counts" if number == 1 else f"{number} count"

    germline = sum(s.get("kind") == "germline" for s in counted)
    tumour = len(counted) - germline
    parts = [f"{count(germline)} towards the inherited (germline) classification"]
    if tumour:
        parts.append(f"{tumour} towards the tumour classifications")
    rest = total - len(counted)
    left = (f" ClinVar marks the other {rest} as not counting, so its breakdown is smaller than the total."
            if rest else "")
    noun = "submission" if total == 1 else "submissions"
    return f"ClinVar holds {total} {noun} for this variant: {' and '.join(parts)}.{left}"


def condition_list(names, limit=6):
    if not names:
        return None
    more = len(names) - limit
    return "; ".join(names[:limit]) + (f"; and {more} more" if more > 0 else "")


def evidence_pack(evidence):
    """Everything the AI may use, already in plain words: no accessions, no long decimals."""
    def value(key):
        return evidence.get(key) or "not available"

    def frequency(key):
        words = frequency_words(evidence.get(key))
        if words:
            return words
        return "not available (lookup failed)" if evidence.get("myvariant_status") == "failed" else "not available"

    submissions = evidence.get("submissions") or []
    return {
        "gene": {"symbol": value("gene"), "full_name": value("gene_name"), "ncbi_summary": value("gene_summary")},
        "change": {"protein": value("protein_change"), "consequence": value("consequence"),
                   "consequence_means": _lookup(CONSEQUENCES, evidence.get("consequence")) or "not available"},
        "inherited_germline": {
            "clinvar_classification": value("classification"),
            "classification_means": _lookup(TERMS, evidence.get("classification")) or "not available",
            "review_status": value("review_status"),
            "review_status_means": _lookup(REVIEW_STATUS, evidence.get("review_status")) or "not available",
            "breakdown": value("explanation"),
            "labs_agree": "no" if evidence.get("conflict") else "not available" if not submissions
            else "only one submission, so there is nothing to compare" if len(submissions) == 1
            else "no disagreement recorded",
            "conditions_the_variant_was_assessed_for": condition_list(evidence.get("germline_conditions"), 4)
            or "no condition is named",
        },
        "tumour_somatic": {
            "clinical_impact": value("somatic_impact"),
            "clinical_impact_means": tier_meaning(evidence.get("somatic_impact")) or "not available",
            "oncogenicity": value("oncogenicity"),
            "oncogenicity_means": _lookup(ONCOGENICITY, evidence.get("oncogenicity")) or "not available",
            "conditions_the_variant_was_assessed_for": condition_list(evidence.get("somatic_conditions"), 4)
            or "no condition is named",
        },
        "frequency_in_gnomad": {"genome_dataset": frequency("gnomad_genome_af"),
                                "exome_dataset": frequency("gnomad_exome_af")},
        "prediction_scores": [{k: s[k] for k in ("name", "result", "meaning")} for s in scores(evidence)]
        or "not available",
    }
