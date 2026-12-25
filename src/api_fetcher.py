import re

import requests

from src.clinvar import BUILDS, LookupFailed, chrom_name, lookup_clinvar, lookup_gene, normalize

BASES = re.compile(r"[ACGTN]+")


def hgvs_id(chrom, pos, ref, alt):
    """MyVariant.info ID for one REF/ALT pair. ValueError if it is not a DNA sequence change."""
    for allele in (ref, alt):
        if not BASES.fullmatch(allele.strip().upper()):
            raise ValueError(f"Unsupported allele: {allele!r}")
    pos, ref, alt = normalize(pos, ref, alt)
    if not ref and not alt:
        raise ValueError("REF and ALT are the same.")
    start = f"chr{chrom_name(chrom)}:g."
    if len(ref) == 1 and len(alt) == 1:
        return f"{start}{pos}{ref}>{alt}"
    if not ref:
        return f"{start}{pos - 1}_{pos}ins{alt}"
    span = str(pos) if len(ref) == 1 else f"{pos}_{pos + len(ref) - 1}"
    return f"{start}{span}{'delins' + alt if alt else 'del'}"


MYVARIANT = "https://myvariant.info/v1/variant/"
FIELDS = {
    "gnomad_genome_af": "gnomad_genome.af.af",
    "gnomad_exome_af": "gnomad_exome.af.af",
    "cadd_phred": "cadd.phred",
    "revel": "dbnsfp.revel.score",
    "sift": "dbnsfp.sift.pred",
    "polyphen": "dbnsfp.polyphen2.hdiv.pred",
}


def _dig(data, path):
    """Value at a dotted path. Lists (one entry per transcript) are joined, unique values only."""
    values = [data]
    for key in path.split("."):
        values = [v for item in values for v in (item if isinstance(item, list) else [item])]
        values = [item[key] for item in values if isinstance(item, dict) and key in item]
    values = [v for item in values for v in (item if isinstance(item, list) else [item]) if v is not None]
    unique = list(dict.fromkeys(values))
    if not unique:
        return None
    return unique[0] if len(unique) == 1 else ", ".join(map(str, unique))


def _myvariant(hgvs, assembly):
    """(status, data) where status is ok, not_found or failed."""
    fields = ",".join(FIELDS.values()) + ",dbsnp.gene.symbol"
    try:
        response = requests.get(MYVARIANT + hgvs, params={"assembly": assembly, "fields": fields}, timeout=20)
        if response.status_code == 404:
            return "not_found", {}
        if response.status_code == 200:
            return "ok", response.json()
    except (requests.RequestException, ValueError) as e:
        print(f"MyVariant error: {type(e).__name__}")
    return "failed", {}


def fetch_variant(chrom, pos, ref, alt, assembly):
    """Everything known about one REF/ALT pair. Unknown values are None, never guessed."""
    if assembly not in BUILDS:
        raise ValueError(f"assembly must be hg19 or hg38, not {assembly!r}")
    result = dict.fromkeys(
        ["hgvs", "gene", "classification", "review_status", "explanation", "variation_id", "accession",
         "somatic_impact", "somatic_impact_review_status",
         "gene_id", "gene_name", "gene_summary", "protein_change", "consequence", "oncogenicity", "oncogenicity_review_status", *FIELDS]
    )
    result.update(assembly=assembly, conflict=False, submissions=[], myvariant_status=None, message="")
    try:
        result["hgvs"] = hgvs_id(chrom, pos, ref, alt)
    except ValueError as e:
        return {**result, "status": "unsupported", "message": str(e)}

    status, data = _myvariant(result["hgvs"], assembly)
    result["myvariant_status"] = status
    for key, path in FIELDS.items():
        result[key] = _dig(data, path)

    try:
        clinvar = lookup_clinvar(chrom, pos, ref, alt, assembly)
    except LookupFailed as e:
        return {**result, "status": "lookup_failed",
                "message": f"Lookup failed. {e} This says nothing about the variant."}
    result.update(clinvar or {})
    if result["gene_id"]:
        gene = lookup_gene(result["gene_id"])
        if gene:
            result.update(gene_name=gene["gene_name"], gene_summary=gene["gene_summary"])
    result["gene"] = result["gene"] or _dig(data, "dbsnp.gene.symbol")

    if clinvar or any(result[key] is not None for key in FIELDS):
        message = "" if clinvar else "No matching ClinVar record."
        return {**result, "status": "found", "message": message}
    if status == "failed":
        return {**result, "status": "lookup_failed",
                "message": "Lookup failed: MyVariant.info did not answer and ClinVar has no match."}
    return {**result, "status": "not_found",
            "message": f"Not found in ClinVar or MyVariant.info on {assembly}. Check the genome build."}
