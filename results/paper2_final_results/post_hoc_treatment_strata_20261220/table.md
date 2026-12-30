# IDH AUROC within the treatment strata (post hoc, descriptive)

**Specified in the protocol but not run before unblinding; analysed post hoc after unblinding, descriptive only. No significance tests.**

Rules: RULES.md (SHA-256 551751ef8f71092e891054c65433697ab4e567768c37c9d7a033e68db42236e7), written and hashed before this table was computed. Requested by Amel Omri after the supervisors' reply of 20 Dec 2026.

Unit: patient, first post-treatment examination, expert masks, frozen predictions (development: out of fold). AUROC (95% CI): patient-level bootstrap, 2,000 resamples stratified by IDH within the stratum, seed 2026 (frozen evaluation code). Shown only when the stratum has at least 10 IDH-mutant and at least 10 IDH-wildtype patients. "IDH missing": patients of the cohort with this level who are not analysed because their IDH label is missing (UCSD: not measured). No significance tests, no p-values, no between-model differences.

## Development: 189 patients (102 IDH-mutant / 87 IDH-wildtype)

| variable | level | patients | IDH-mutant | IDH-wildtype | IDH missing | arm A | radiomics + age (nested) | volumes + age | age only |
|---|---|---|---|---|---|---|---|---|---|
| Radiotherapy before the scan | yes | 151 | 65 | 86 | 0 | 0.892 (0.837 to 0.941) | 0.862 (0.799 to 0.915) | 0.903 (0.848 to 0.947) | 0.774 (0.694 to 0.850) |
| Radiotherapy before the scan | no | 9 | 9 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Radiotherapy before the scan | missing | 29 | 28 | 1 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | yes | 166 | 80 | 86 | 0 | 0.902 (0.853 to 0.944) | 0.874 (0.818 to 0.923) | 0.910 (0.862 to 0.951) | 0.752 (0.672 to 0.821) |
| Chemotherapy before the scan | no | 8 | 7 | 1 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | missing | 15 | 15 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | chemo | 62 | 21 | 41 | 0 | 0.875 (0.764 to 0.962) | 0.872 (0.770 to 0.955) | 0.894 (0.791 to 0.971) | 0.854 (0.750 to 0.942) |
| Treatment at the time of the scan | RT | 1 | 0 | 1 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | none | 126 | 81 | 45 | 0 | 0.885 (0.809 to 0.946) | 0.860 (0.782 to 0.931) | 0.905 (0.837 to 0.960) | 0.747 (0.658 to 0.835) |
| Treatment at the time of the scan | missing | 0 | 0 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |

## Held-out UCSF-ALPTDG: 46 patients (24 IDH-mutant / 22 IDH-wildtype)

| variable | level | patients | IDH-mutant | IDH-wildtype | IDH missing | arm A | radiomics + age (nested) | volumes + age | age only |
|---|---|---|---|---|---|---|---|---|---|
| Radiotherapy before the scan | yes | 39 | 17 | 22 | 0 | 0.842 (0.708 to 0.949) | 0.888 (0.759 to 0.984) | 0.856 (0.725 to 0.955) | 0.948 (0.874 to 0.995) |
| Radiotherapy before the scan | no | 4 | 4 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Radiotherapy before the scan | missing | 3 | 3 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | yes | 43 | 21 | 22 | 0 | 0.857 (0.738 to 0.952) | 0.903 (0.792 to 0.981) | 0.879 (0.773 to 0.961) | 0.927 (0.844 to 0.989) |
| Chemotherapy before the scan | no | 2 | 2 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | missing | 1 | 1 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | chemo | 23 | 10 | 13 | 0 | 0.846 (0.654 to 0.985) | 0.885 (0.692 to 1.000) | 0.900 (0.731 to 1.000) | 0.965 (0.873 to 1.000) |
| Treatment at the time of the scan | RT | 1 | 1 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | none | 21 | 12 | 9 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | missing | 1 | 1 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |

## External UCSD-PTGBM: 122 patients (12 IDH-mutant / 110 IDH-wildtype)

| variable | level | patients | IDH-mutant | IDH-wildtype | IDH missing | arm A | radiomics + age (nested) | volumes + age | age only |
|---|---|---|---|---|---|---|---|---|---|
| Radiotherapy before the scan | yes | 44 | 6 | 38 | 23 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Radiotherapy before the scan | no | 0 | 0 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Radiotherapy before the scan | missing | 78 | 6 | 72 | 33 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | yes | 44 | 5 | 39 | 24 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | no | 0 | 0 | 0 | 0 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Chemotherapy before the scan | missing | 78 | 7 | 71 | 32 | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) | not estimated (too few patients) |
| Treatment at the time of the scan | not available | | | | | not available | not available | not available | not available |

Footnote: UCSD 'IDH missing' counts patients outside the 122 analysed (IDH not measured); they are not part of any AUROC.

Variable definitions (RULES.md a): UCSF-ALPTDG, frozen Gate 0 strata tables (clinical.py scan_clinical); treatment at the time of the scan as coded (chemo / RT / none), no regrouping. UCSD-PTGBM: radiotherapy and chemotherapy before the scan from the days to first radiation / first chemotherapy start (< 0 yes, >= 0 no, not a number missing; data_checks.py rule written before unblinding); treatment at the time of the scan not available in the UCSD table.
