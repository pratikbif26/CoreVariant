import pandas as pd

BUILD_MARKS = {
    "hg38": ("grch38", "hg38", "248956422"),
    "hg19": ("grch37", "hg19", "b37", "_v37", "249250621"),
}


def detect_build(text):
    """"hg19" or "hg38" if the ##reference or ##contig header lines say so, else None."""
    header = " ".join(line for line in text.splitlines() if line.startswith(("##reference", "##contig"))).lower()
    found = [build for build, marks in BUILD_MARKS.items() if any(mark in header for mark in marks)]
    return found[0] if len(found) == 1 else None


def parse_uploaded_vcf(uploaded_file):
    """
    Parses a VCF BytesIO object from Streamlit and returns a Pandas DataFrame,
    one row per ALT allele. LABEL is unique per row. Empty frame if unreadable.
    """
    try:
        vcf_text = uploaded_file.getvalue().decode("utf-8")
    except UnicodeDecodeError:
        return pd.DataFrame()

    variants = []
    seen = {}
    for line in vcf_text.splitlines():
        columns = line.split("\t")
        if line.startswith("#") or len(columns) < 5:
            continue
        chrom, pos, variant_id, ref, alts = (column.strip() for column in columns[:5])
        if variant_id == ".":
            variant_id = f"{chrom}:{pos}"
        for alt in alts.split(","):
            label = f"{variant_id} {ref}>{alt}"
            seen[label] = seen.get(label, 0) + 1
            if seen[label] > 1:
                label += f" #{seen[label]}"
            variants.append(
                {"CHROM": chrom, "POS": pos, "ID": variant_id, "REF": ref, "ALT": alt, "LABEL": label}
            )

    return pd.DataFrame(variants)
