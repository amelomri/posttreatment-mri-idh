# Data access

No data are included in this repository. Each dataset must be obtained by the user from its provider, under the
provider's terms. The dataset citations are written as in the paper.

| Dataset | Role in the study | Where to obtain it |
|---|---|---|
| UCSF-ALPTDG | development (189 patients) and held-out set (46 patients) | UCSF imaging datasets portal (https://imagingdatasets.ucsf.edu/dataset/2), under a data use agreement for non-commercial research |
| UCSF-PDGM | pre-operative comparison cohort | The Cancer Imaging Archive (TCIA): https://doi.org/10.7937/tcia.bdgf-8v37 |
| UCSD-PTGBM | external test set (122 patients) | The Cancer Imaging Archive (TCIA): https://doi.org/10.7937/fwv2-dt74 |
| BraTS 2024 post-treatment glioma | training data of the segmentation models | the challenge organisers |

## Citations

**UCSF-ALPTDG.** Brandon K. K. Fields, Evan Calabrese, John Mongan, Soonmee Cha, Christopher P. Hess, Leo P. Sugrue,
Susan M. Chang, Tracy L. Luks, Javier E. Villanueva-Meyer, Andreas M. Rauschecker, and Jeffrey D. Rudie. The
University of California San Francisco adult longitudinal post-treatment diffuse glioma MRI dataset. Radiology:
Artificial Intelligence, 6(4):e230182, 2024. doi: 10.1148/ryai.230182.

**UCSF-PDGM.** Evan Calabrese, Javier E. Villanueva-Meyer, Jeffrey D. Rudie, Andreas M. Rauschecker, Ujjwal Baid,
Spyridon Bakas, Soonmee Cha, John T. Mongan, and Christopher P. Hess. The University of California San Francisco
preoperative diffuse glioma MRI dataset. Radiology: Artificial Intelligence, 4(6):e220058, 2022. doi:
10.1148/ryai.220058.

**UCSD-PTGBM.** Louis Gagnon, Diviya Gupta, Uyen Nguyen, Maria Correia de Verdier, Rachit Saluja, George Mastorakos,
Nathan White, Vanessa Goodwill, Carrie R. McDonald, Thomas Beaumont, et al. The University of California San Diego
post-treatment glioblastoma (UCSD-PTGBM) annotated multimodal MRI dataset. Scientific Data, 13:183, 2026. doi:
10.1038/s41597-025-06499-z.

**BraTS 2024.** Maria Correia de Verdier, Rachit Saluja, et al. The 2024 brain tumor segmentation (BraTS) challenge:
Glioma segmentation on post-treatment MRI. arXiv preprint arXiv:2405.18368, 2024.

**TCIA.** The paper also cites the publication that describes The Cancer Imaging Archive: The cancer imaging
archive (TCIA): Maintaining and operating a public information repository. Journal of Digital Imaging,
26(6):1045–1057, 2013. doi: 10.1007/s10278-013-9622-7.

## Patient-level split information

The study's patient-level split (development folds and held-out set) is not included: it lists UCSF-ALPTDG
identifiers, and UCSF-ALPTDG is distributed under a data use agreement. The split and the original frozen files are
available from the corresponding author on reasonable request, subject to the dataset usage agreements. The SHA-256 of
the split file is given in [protocol/PROTOCOL_HASHES.md](../protocol/PROTOCOL_HASHES.md). The format of the split
file is described in [RUN.md](RUN.md#split-file).

In the redacted copies of this repository, patient identifiers are replaced by codes
([protocol/REDACTIONS.md](../protocol/REDACTIONS.md)).

## Expected layout

The code reads the data from fixed folders that are set in the configuration files (for example
`code/paper2_radiogenomics/configs/paths.yaml` and each stage's `config.sh`), and many scripts use paths relative to
the home folder directly. Rebuild the study's folders in your home folder as described in
[RUN.md](RUN.md#folder-layout), point these configuration files to your copy of the data, and use the providers'
identifiers of your own copy.
