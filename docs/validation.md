# Lookup accuracy

**28 of 28** variants returned the expected ClinVar record and classification (run on 2026-12-25).

This measures **lookup accuracy**: whether the app finds the right ClinVar record for a VCF row. It is **not** clinical or diagnostic accuracy. The classification comes from ClinVar itself, so this says nothing about whether ClinVar is right.

## How the variants were chosen

- The list, with expected results, was saved before the lookup was run ([validation_variants.csv](validation_variants.csv), SHA-256 `91cb0d5e3e35e026ca341d79607f8a69c83c9ced973f9d5c3077d620704ed6d0`).
- A fixed rule picked them (`scripts/select_validation_variants.py`): the first ClinVar search result per gene that fits the category. No variant was swapped afterwards.
- Variants used while building the app were excluded.
- "Not in ClinVar" rows are made up: a real position with 15 extra bases inserted.

## Limits

- 28 variants is a small sample. ClinVar lists newer records first, so these lean recent.
- Alleles are at most 50 bases, and indels are written as ClinVar writes them in VCF. Differently aligned indels are not tested.
- Expected values and the lookup both read ClinVar through NCBI.
- gnomAD frequency, in-silico scores, somatic fields and the AI summary are not measured.

## Results by category

| Category | Passed |
|---|---|
| SNV | 4 of 4 |
| deletion | 4 of 4 |
| insertion | 4 of 4 |
| benign | 4 of 4 |
| VUS | 4 of 4 |
| conflicting | 4 of 4 |
| not in ClinVar | 4 of 4 |

## Every result

| # | Category | Gene | Build | Change | Expected | Got | Result |
|---|---|---|---|---|---|---|---|
| 1 | SNV | BRCA1 | hg19 | 17:41246676 A>C | Pathogenic (ID 5019127) | Pathogenic (ID 5019127) | pass |
| 2 | SNV | BRCA2 | hg38 | 13:32332886 G>T | Pathogenic (ID 5042478) | Pathogenic (ID 5042478) | pass |
| 3 | SNV | CFTR | hg19 | 7:117176632 A>T | Pathogenic (ID 5047612) | Pathogenic (ID 5047612) | pass |
| 4 | SNV | TP53 | hg38 | 17:7674246 G>T | Pathogenic (ID 4189258) | Pathogenic (ID 4189258) | pass |
| 5 | deletion | MLH1 | hg19 | 3:37035060 AT>A | Pathogenic (ID 5043584) | Pathogenic (ID 5043584) | pass |
| 6 | deletion | MSH2 | hg38 | 2:47475079 TTGTCAGC>T | Pathogenic (ID 4884295) | Pathogenic (ID 4884295) | pass |
| 7 | deletion | LDLR | hg19 | 19:11240294 CAG>C | Pathogenic (ID 5043241) | Pathogenic (ID 5043241) | pass |
| 8 | deletion | APC | hg38 | 5:112835145 AG>A | Pathogenic (ID 5042277) | Pathogenic (ID 5042277) | pass |
| 9 | insertion | PTEN | hg19 | 10:89712010 A>AC | Pathogenic (ID 5042872) | Pathogenic (ID 5042872) | pass |
| 10 | insertion | ATM | hg38 | 11:108253924 G>GTA | Pathogenic (ID 5042620) | Pathogenic (ID 5042620) | pass |
| 11 | insertion | PAH | hg19 | 12:103260431 T>TC | Pathogenic (ID 5042834) | Pathogenic (ID 5042834) | pass |
| 12 | insertion | MYH7 | hg38 | 14:23415475 A>ATCT | Pathogenic (ID 143217) | Pathogenic (ID 143217) | pass |
| 13 | benign | BRCA1 | hg19 | 17:41244907 C>G | Benign (ID 4856533) | Benign (ID 4856533) | pass |
| 14 | benign | BRCA2 | hg38 | 13:32379321 A>G | Benign (ID 4867809) | Benign (ID 4867809) | pass |
| 15 | benign | CFTR | hg19 | 7:117282653 CA>C | Benign (ID 4771833) | Benign (ID 4771833) | pass |
| 16 | benign | TP53 | hg38 | 17:7676216 T>A | Benign (ID 4865867) | Benign (ID 4865867) | pass |
| 17 | VUS | MLH1 | hg19 | 3:37042527 T>C | Uncertain significance (ID 5024536) | Uncertain significance (ID 5024536) | pass |
| 18 | VUS | MSH2 | hg38 | 2:47403397 C>A | Uncertain significance (ID 5040259) | Uncertain significance (ID 5040259) | pass |
| 19 | VUS | LDLR | hg19 | 19:11226808 T>C | Uncertain significance (ID 5042760) | Uncertain significance (ID 5042760) | pass |
| 20 | VUS | APC | hg38 | 5:112815550 C>A | Uncertain significance (ID 5026209) | Uncertain significance (ID 5026209) | pass |
| 21 | conflicting | PTEN | hg19 | 10:89692910 G>T | Conflicting classifications of pathogenicity (ID 4854628) | Conflicting classifications of pathogenicity (ID 4854628) | pass |
| 22 | conflicting | ATM | hg38 | 11:108344048 G>A | Conflicting classifications of pathogenicity (ID 4914000) | Conflicting classifications of pathogenicity (ID 4914000) | pass |
| 23 | conflicting | PAH | hg19 | 12:103260381 A>T | Conflicting classifications of pathogenicity (ID 3769446) | Conflicting classifications of pathogenicity (ID 3769446) | pass |
| 24 | conflicting | MYH7 | hg38 | 14:23424130 T>G | Conflicting classifications of pathogenicity (ID 4857461) | Conflicting classifications of pathogenicity (ID 4857461) | pass |
| 25 | not in ClinVar | BRCA1 | hg19 | 17:41246676 A>AGTCAGTCAGGTTA... | not found | not found | pass |
| 26 | not in ClinVar | BRCA2 | hg38 | 13:32332886 G>GGTCAGTCAGGTTA... | not found | not found | pass |
| 27 | not in ClinVar | CFTR | hg19 | 7:117176632 A>AGTCAGTCAGGTTA... | not found | not found | pass |
| 28 | not in ClinVar | TP53 | hg38 | 17:7674246 G>GGTCAGTCAGGTTA... | not found | not found | pass |

Rerun with `python scripts/compare_clinvar.py`. ClinVar changes, so later runs can differ.
