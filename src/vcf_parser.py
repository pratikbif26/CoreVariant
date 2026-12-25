"""Read a small VCF. Anything that cannot be handled is rejected or counted, never silently dropped."""
import re

MAX_BYTES = 1024 * 1024
MAX_VARIANTS = 20

BUILD_MARKS = {
    "hg38": ("grch38", "hg38", "248956422"),
    "hg19": ("grch37", "hg19", "b37", "_v37", "249250621"),
}

# Public ClinVar variants with made-up genotypes, so the app can be tried without a file.
SAMPLE_VCF = "\n".join([
    "##fileformat=VCFv4.2",
    "##reference=GRCh37",
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tDEMO",
    "7\t140453136\tBRAF_V600E\tA\tT\t.\t.\t.\tGT\t0/1",
    "17\t41276044\tBRCA1_185delAG\tACT\tA\t.\t.\t.\tGT\t0/1",
    "7\t117199644\tCFTR_F508del\tATCT\tA\t.\t.\t.\tGT\t1/1",
    "11\t5248232\tHBB_sickle\tT\tA\t.\t.\t.\tGT\t./.",
    "12\t25398284\tKRAS_G12D\tC\tT\t.\t.\t.\tGT\t0/0",
]) + "\n"


class VcfError(Exception):
    """The file cannot be used. The message is safe to show to the user."""

    def __init__(self, message, too_large=False):
        super().__init__(message)
        self.too_large = too_large


def detect_build(text):
    """"hg19" or "hg38" if the ##reference or ##contig header lines say so, else None."""
    header = " ".join(line for line in text.splitlines() if line.startswith(("##reference", "##contig"))).lower()
    found = [build for build, marks in BUILD_MARKS.items() if any(mark in header for mark in marks)]
    return found[0] if len(found) == 1 else None


def _genotype(columns, column, allele):
    """What to show for this ALT allele, or None if the sample does not carry it."""
    keys = columns[8].split(":") if len(columns) > 8 else []
    if "GT" not in keys:
        return "not in file"
    values = columns[column].split(":") if len(columns) > column else []
    index = keys.index("GT")
    call = values[index].strip() if len(values) > index else ""
    alleles = re.split(r"[/|]", call)
    if str(allele) in alleles:
        return call
    if "." in alleles or not call:
        return "genotype unknown"
    return None


def parse_vcf(data, sample=None):
    """
    One entry per ALT allele the sample may carry. With several samples and none chosen,
    returns needs_sample=True and no variants. Raises VcfError with the reason.
    """
    if len(data) > MAX_BYTES:
        raise VcfError("This file is larger than 1 MB. Nothing was processed.", too_large=True)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise VcfError("The file is not readable text.") from None
    if not text.strip():
        raise VcfError("The file is empty.")

    lines = text.splitlines()
    header = next((line.split("\t") for line in lines if line.startswith("#CHROM")), [])
    samples = [name.strip() for name in header[9:]]
    rows = [line.split("\t") for line in lines if line.strip() and not line.startswith("#")]
    readable = [columns for columns in rows if len(columns) >= 5]
    if not readable:
        if header or text.startswith("##fileformat"):
            raise VcfError("The file has a VCF header but no variant rows.")
        raise VcfError("This does not look like a VCF file: it has no tab-separated variant rows.")
    if not header and any(len(columns) > 9 for columns in readable):
        raise VcfError("The file has genotype columns but no #CHROM header line, so samples cannot be told apart.")
    if sample is not None and sample not in samples:
        raise VcfError(f"There is no sample named {sample!r} in this file.")

    result = {
        "samples": samples, "sample": sample or (samples[0] if len(samples) == 1 else None),
        "needs_sample": False, "variants": [], "skipped": 0,
        "unreadable": len(rows) - len(readable), "build": detect_build(text),
    }
    if samples and result["sample"] is None:
        return {**result, "needs_sample": True}

    column = 9 + samples.index(result["sample"]) if samples else None
    seen = {}
    for columns in readable:
        chrom, pos, variant_id, ref, alts = (value.strip() for value in columns[:5])
        if variant_id == ".":
            variant_id = f"{chrom}:{pos}"
        for allele, alt in enumerate(alts.split(","), 1):
            genotype = _genotype(columns, column, allele) if column else "not in file"
            if genotype is None:
                result["skipped"] += 1
                continue
            label = f"{variant_id} {ref}>{alt}"
            seen[label] = seen.get(label, 0) + 1
            if seen[label] > 1:
                label += f" #{seen[label]}"
            result["variants"].append({
                "CHROM": chrom, "POS": pos, "ID": variant_id, "REF": ref, "ALT": alt,
                "GENOTYPE": genotype, "LABEL": label,
            })

    count = len(result["variants"])
    if count > MAX_VARIANTS:
        raise VcfError(f"This file has {count} variants to look up; the limit is {MAX_VARIANTS}. "
                       "Nothing was processed.", too_large=True)
    return result
