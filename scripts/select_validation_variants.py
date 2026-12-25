"""Pick the validation variants by a fixed rule and save them with their expected results.

Run once, before compare_clinvar.py. Expected values come from each ClinVar record fetched by ID;
the lookup under test is not used. ClinVar changes over time, so the CSV is the frozen record.
"""
import csv
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.clinvar import _post  # throttled transport only

OUT = Path(__file__).resolve().parents[1] / "docs" / "validation_variants.csv"
# Used while building the app, so they would not be a fair test.
USED = {"13961", "7105", "17662", "266902", "231244", "51743", "12582", "15333"}
GENES = ["BRCA1", "BRCA2", "CFTR", "TP53", "MLH1", "MSH2", "LDLR", "APC", "PTEN", "ATM", "PAH", "MYH7"]
NOVEL = "GTCAGTCAGGTTACA"  # appended to a real reference base to make a change ClinVar should not have
BUILDS = {"hg19": "GRCh37", "hg38": "GRCh38"}


def snv(ref, alt):
    return len(ref) == len(alt) == 1


def deletion(ref, alt):
    return len(ref) > len(alt) == 1 and ref[0] == alt


def insertion(ref, alt):
    return len(alt) > len(ref) == 1 and alt[0] == ref


# category, ClinVar search property, allele shape, accepted germline classification
CATEGORIES = [
    ("SNV", "clinsig_pathogenic", snv, "Pathogenic"),
    ("deletion", "clinsig_pathogenic", deletion, "Pathogenic"),
    ("insertion", "clinsig_pathogenic", insertion, "Pathogenic"),
    ("benign", "clinsig_benign", None, "Benign"),
    ("VUS", "clinsig_vus", None, "Uncertain significance"),
    ("conflicting", "clinsig_has_conflicts", None, "Conflicting classifications of pathogenicity"),
]


def first_match(gene, prop, shape, wanted, build):
    """The first record in ClinVar's search order that fits the category."""
    found = _post("esearch", term=f"{gene}[gene] AND {prop}[prop]", retmode="json", retmax=200)
    ids = [i for i in found.json()["esearchresult"]["idlist"] if i not in USED]
    for start in range(0, len(ids), 20):
        xml = _post("efetch", id=",".join(ids[start:start + 20]), rettype="vcv", is_variationid="true").content
        for record in ET.fromstring(xml).findall("VariationArchive"):
            call = record.findtext("ClassifiedRecord/Classifications/GermlineClassification/Description")
            if call != wanted:
                continue
            for loc in record.findall("ClassifiedRecord/SimpleAllele/Location/SequenceLocation"):
                ref, alt = loc.get("referenceAlleleVCF"), loc.get("alternateAlleleVCF")
                if (loc.get("Assembly") == BUILDS[build] and loc.get("positionVCF")
                        and len(ref) <= 50 and len(alt) <= 50 and (shape is None or shape(ref, alt))):
                    return {"gene": gene, "build": build, "chrom": loc.get("Chr"), "pos": loc.get("positionVCF"),
                            "ref": ref, "alt": alt, "expected_status": "found",
                            "expected_variation_id": record.get("VariationID"), "expected_classification": call}
    return None


def main():
    if OUT.exists():
        sys.exit(f"{OUT} already exists. The list is chosen once.")
    rows = []
    for number, (category, prop, shape, wanted) in enumerate(CATEGORIES):
        for i in range(4):
            gene = GENES[(number * 4 + i) % len(GENES)]
            row = first_match(gene, prop, shape, wanted, "hg19" if i % 2 == 0 else "hg38")
            if row is None:
                sys.exit(f"No {category} candidate for {gene}")
            rows.append({"category": category, **row})
            print(category, gene, row["expected_variation_id"], flush=True)
    for base in [r for r in rows if r["category"] == "SNV"]:
        rows.append({**base, "category": "not in ClinVar", "alt": base["ref"] + NOVEL,
                     "expected_status": "not_found", "expected_variation_id": "", "expected_classification": ""})
    with OUT.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved {len(rows)} variants")


if __name__ == "__main__":
    main()
