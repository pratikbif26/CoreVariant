"""ClinVar lookup through NCBI E-utilities, matched on the VCF position and alleles."""
import re
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter

import requests

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MIN_INTERVAL = 0.34  # NCBI allows 3 requests per second without an API key
MAX_HITS = 500
# shortcut: ClinVar indexes the shifted start of an indel; inside repeats longer than this it is missed.
PAD = 50
BUILDS = {"hg19": ("GRCh37", "chrpos37"), "hg38": ("GRCh38", "chrpos")}
_last_request = 0.0
_throttle = threading.Lock()  # the API serves requests on several threads


class LookupFailed(Exception):
    """The source could not be asked. This says nothing about the variant."""


def chrom_name(chrom):
    """"chr17" or "17" -> "17"; "chrM" or "M" -> "MT"."""
    name = re.sub(r"^chr", "", str(chrom).strip(), flags=re.IGNORECASE).upper()
    return "MT" if name == "M" else name


def normalize(pos, ref, alt):
    """Uppercase, then drop the bases REF and ALT share at the start and at the end."""
    pos, ref, alt = int(pos), ref.strip().upper(), alt.strip().upper()
    while ref and alt and ref[0] == alt[0]:
        pos, ref, alt = pos + 1, ref[1:], alt[1:]
    while ref and alt and ref[-1] == alt[-1]:
        ref, alt = ref[:-1], alt[:-1]
    return pos, ref, alt


def _post(tool, **data):
    """One E-utilities call, throttled, retried twice on 429, 5xx and network errors."""
    global _last_request
    for attempt in range(3):
        with _throttle:
            time.sleep(max(0.0, _last_request + MIN_INTERVAL - time.monotonic()))
            _last_request = time.monotonic()
        try:
            response = requests.post(f"{EUTILS}/{tool}.fcgi", data={"db": "clinvar", **data}, timeout=20)
        except requests.RequestException:
            error = "Could not reach ClinVar. Check your internet connection and try again."
        else:
            if response.status_code == 200:
                return response
            if response.status_code == 429:
                error = "ClinVar is limiting requests right now. Wait a minute and try again."
            else:
                error = f"ClinVar is having problems (HTTP {response.status_code}). Try again later."
                if response.status_code < 500:
                    break
        time.sleep(attempt + 1)
    raise LookupFailed(error)


def _candidates(chrom, pos, ref, alt, field):
    """IDs of records near the position whose length change fits this variant."""
    term = f"{chrom}[chr] AND {pos}:{pos + len(ref) + PAD}[{field}]"
    found = _post("esearch", term=term, retmode="json", retmax=MAX_HITS).json()["esearchresult"]
    if "ERROR" in found or int(found["count"]) > MAX_HITS:
        raise LookupFailed("ClinVar search failed or returned too many records to check.")
    ids = found["idlist"]
    keep = []
    for i in range(0, len(ids), 200):
        batch = ids[i:i + 200]
        summaries = _post("esummary", id=",".join(batch), retmode="json").json()["result"]
        for uid in batch:
            sets = summaries[uid].get("variation_set") or [{}]
            spdi = sets[0].get("canonical_spdi", "").split(":")
            if len(spdi) != 4 or len(spdi[2]) - len(spdi[3]) == len(ref) - len(alt):
                keep.append(uid)
    return keep


def _side(call):
    call = (call or "").lower()
    if call.startswith(("pathogenic", "likely pathogenic")):
        return "pathogenic"
    if call.startswith(("benign", "likely benign", "uncertain")):
        return "other"
    return None


def _conditions(record, *kinds):
    """Condition names ClinVar lists for these kinds of classification, gathered from its submissions."""
    names = []
    for kind in kinds:
        path = f"ClassifiedRecord/Classifications/{kind}/ConditionList/TraitSet/Trait/Name/ElementValue[@Type='Preferred']"
        names += [e.text for e in record.findall(path) if e.text not in (None, "not provided", "not specified")]
    # Those ClinVar lists most often come first, so a short list keeps the main ones.
    return [name for name, _ in Counter(names).most_common()]


def _change(record):
    """Protein change and consequence on the MANE Select transcript."""
    for hgvs in record.findall("ClassifiedRecord/SimpleAllele/HGVSlist/HGVS"):
        coding = hgvs.find("NucleotideExpression")
        if coding is None or not coding.get("MANESelect"):
            continue
        protein = hgvs.find("ProteinExpression")
        consequence = hgvs.find("MolecularConsequence")
        change = None if protein is None else protein.get("change")
        if change:
            return change, None if consequence is None else consequence.get("Type")
    return None, None


def _parse(record):
    germline = "ClassifiedRecord/Classifications/GermlineClassification/"
    impact = "ClassifiedRecord/Classifications/SomaticClinicalImpact/"
    oncogenicity = "ClassifiedRecord/Classifications/OncogenicityClassification/"
    submissions = []
    for assertion in record.findall("ClassifiedRecord/ClinicalAssertionList/ClinicalAssertion"):
        accession = assertion.find("ClinVarAccession")
        call = assertion.find("Classification")
        kind = "germline"
        if call is not None and call.find("SomaticClinicalImpact") is not None:
            kind = "somatic"
        elif call is not None and call.find("OncogenicityClassification") is not None:
            kind = "oncogenicity"
        submissions.append({
            "kind": kind,
            "contributes": assertion.get("ContributesToAggregateClassification") == "true",
            "accession": accession.get("Accession"),
            "submitter": accession.get("SubmitterName"),
            "classification": assertion.findtext("Classification/GermlineClassification"),
            "review_status": assertion.findtext("Classification/ReviewStatus"),
        })
    classification = record.findtext(germline + "Description")
    sides = {_side(s["classification"]) for s in submissions}
    genes = record.findall("ClassifiedRecord/SimpleAllele/GeneList/Gene")
    protein_change, consequence = _change(record)
    # A record can list neighbouring loci too; the named gene comes before the "LOC" placeholders.
    main = sorted(genes, key=lambda g: (g.get("Symbol") or "").startswith("LOC"))
    return {
        "gene_id": main[0].get("GeneID") if main else None,
        "protein_change": protein_change,
        "consequence": consequence,
        "germline_conditions": _conditions(record, "GermlineClassification"),
        "somatic_conditions": _conditions(record, "SomaticClinicalImpact", "OncogenicityClassification"),
        "variation_id": record.get("VariationID"),
        "accession": record.get("Accession"),
        "gene": ", ".join(g.get("Symbol") for g in genes) or None,
        "classification": classification,
        "review_status": record.findtext(germline + "ReviewStatus"),
        "explanation": record.findtext(germline + "Explanation"),
        "somatic_impact": record.findtext(impact + "Description"),
        "somatic_impact_review_status": record.findtext(impact + "ReviewStatus"),
        "oncogenicity": record.findtext(oncogenicity + "Description"),
        "oncogenicity_review_status": record.findtext(oncogenicity + "ReviewStatus"),
        "conflict": "conflicting" in (classification or "").lower() or {"pathogenic", "other"} <= sides,
        "submissions": submissions,
    }


def lookup_gene(gene_id):
    """Full name and summary from NCBI Gene, or None if it could not be fetched."""
    try:
        record = _post("esummary", db="gene", id=gene_id, retmode="json").json()["result"][str(gene_id)]
        return {"symbol": record.get("name"), "gene_name": record.get("description") or None,
                "gene_summary": record.get("summary") or None}
    except (LookupFailed, ValueError, KeyError):
        return None


def lookup_clinvar(chrom, pos, ref, alt, assembly):
    """The ClinVar record for exactly this change, or None. Raises LookupFailed."""
    build, field = BUILDS[assembly]
    chrom, pos, ref, alt = chrom_name(chrom), int(pos), ref.strip().upper(), alt.strip().upper()
    wanted = normalize(pos, ref, alt)
    try:
        ids = _candidates(chrom, pos, ref, alt, field)
        if not ids:
            return None
        xml = _post("efetch", id=",".join(ids), rettype="vcv", is_variationid="true").content
        for record in ET.fromstring(xml).findall("VariationArchive"):
            for loc in record.findall("ClassifiedRecord/SimpleAllele/Location/SequenceLocation"):
                if (loc.get("Assembly") == build and loc.get("Chr") == chrom and loc.get("positionVCF")
                        and normalize(loc.get("positionVCF"), loc.get("referenceAlleleVCF"),
                                      loc.get("alternateAlleleVCF")) == wanted):
                    return _parse(record)
    except (ValueError, KeyError, ET.ParseError) as e:  # a reply we cannot read is not "not found"
        raise LookupFailed(f"ClinVar sent a reply that could not be read ({type(e).__name__}). Try again later.") from e
    return None
