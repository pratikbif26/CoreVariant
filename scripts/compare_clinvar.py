"""Run the app's lookup on every saved validation variant and write all results, pass or fail."""
import csv
import datetime
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.api_fetcher import fetch_variant

SOURCE = ROOT / "docs" / "validation_variants.csv"
REPORT = ROOT / "docs" / "validation.md"


def short(text, limit=14):
    return text if len(text) <= limit else text[:limit] + "..."


def answer(status, variation_id, classification):
    return f"{classification} (ID {variation_id})" if status == "found" else status.replace("_", " ")


def main():
    rows = list(csv.DictReader(SOURCE.open()))
    table, totals = [], {}
    for number, row in enumerate(rows, 1):
        got = fetch_variant(row["chrom"], row["pos"], row["ref"], row["alt"], row["build"])
        passed = got["status"] == row["expected_status"] and (got["variation_id"] or "") == row[
            "expected_variation_id"] and (got["classification"] or "") == row["expected_classification"]
        total = totals.setdefault(row["category"], [0, 0])
        total[0] += passed
        total[1] += 1
        change = f"{row['chrom']}:{row['pos']} {short(row['ref'])}>{short(row['alt'])}"
        table.append(
            f"| {number} | {row['category']} | {row['gene']} | {row['build']} | {change} | "
            f"{answer(row['expected_status'], row['expected_variation_id'], row['expected_classification'])} | "
            f"{answer(got['status'], got['variation_id'], got['classification'])} | {'pass' if passed else '**FAIL**'} |")
        print(number, "pass" if passed else "FAIL", flush=True)

    passed, count = (sum(t[i] for t in totals.values()) for i in (0, 1))
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    REPORT.write_text("\n".join([
        "# Lookup accuracy", "",
        f"**{passed} of {count}** variants returned the expected ClinVar record and classification "
        f"(run on {datetime.date.today()}).", "",
        "This measures **lookup accuracy**: whether the app finds the right ClinVar record for a VCF row. "
        "It is **not** clinical or diagnostic accuracy. The classification comes from ClinVar itself, "
        "so this says nothing about whether ClinVar is right.", "",
        "## How the variants were chosen", "",
        "- The list, with expected results, was saved before the lookup was run "
        f"([validation_variants.csv](validation_variants.csv), SHA-256 `{digest}`).",
        "- A fixed rule picked them (`scripts/select_validation_variants.py`): the first ClinVar search result "
        "per gene that fits the category. No variant was swapped afterwards.",
        "- Variants used while building the app were excluded.",
        "- \"Not in ClinVar\" rows are made up: a real position with 15 extra bases inserted.", "",
        "## Limits", "",
        "- 28 variants is a small sample. ClinVar lists newer records first, so these lean recent.",
        "- Alleles are at most 50 bases, and indels are written as ClinVar writes them in VCF. "
        "Differently aligned indels are not tested.",
        "- Expected values and the lookup both read ClinVar through NCBI.",
        "- gnomAD frequency, in-silico scores, somatic fields and the AI summary are not measured.", "",
        "## Results by category", "", "| Category | Passed |", "|---|---|",
        *[f"| {name} | {t[0]} of {t[1]} |" for name, t in totals.items()], "",
        "## Every result", "",
        "| # | Category | Gene | Build | Change | Expected | Got | Result |", "|---|---|---|---|---|---|---|---|",
        *table, "",
        "Rerun with `python scripts/compare_clinvar.py`. ClinVar changes, so later runs can differ.", "",
    ]))
    print(f"{passed}/{count}")


if __name__ == "__main__":
    main()
