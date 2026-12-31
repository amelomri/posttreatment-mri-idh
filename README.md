# Beyond Age and AUROC: Evaluating IDH Prediction from Post-Treatment Glioma MRI under Domain Shift and Segmentation Errors

Source code, configuration files, execution instructions, and copies of the frozen protocol and amendments of the
study.

**Status:** Manuscript submitted.

**Authors**

- Amel Omri, RISC Laboratory, ENIT, University of Tunis El Manar (corresponding author)
- Khaoula ElBedoui, LIMTIC Laboratory, ISI, University of Tunis El Manar; ENICarthage, University of Carthage
- Giansalvo Cirrincione, LTI Laboratory, University of Picardie Jules Verne
- Safya Belghith, RISC Laboratory, ENIT, University of Tunis El Manar

## The study

Under a pre-specified protocol, we compared a region-token CNN–Transformer that takes age as an input (RT-Transformer
+ age) with age-only, volumetric and nested radiomics models for predicting IDH status from post-treatment glioma
MRI. Models were developed on 189 UCSF-ALPTDG patients by patient-level five-fold cross-validation and evaluated once,
in a blinded inference phase followed by an unblinded analysis phase, on 46 held-out UCSF-ALPTDG patients and 122
external UCSD-PTGBM patients. The evaluation reports discrimination against an age-only baseline, behaviour under
domain shift, and the stability of individual predictions when expert masks are replaced by automatic nnU-Net masks.
Rules, models, decision thresholds and code were frozen with their SHA-256 values before the held-out and external
evaluation; changes made during the final evaluation are recorded in dated implementation notes, and the post hoc
analyses added after the final evaluation are labelled as such.

## What is in this repository

| Folder | Content |
|---|---|
| [`code/`](code/) | The code as it was run, in its original folders (see [docs/RUN.md](docs/RUN.md)). `code/paper2_radiogenomics/` holds the project package (`src/radiogenomics`), configurations, nnU-Net plans and the code of every stage; the other `code/paper2_*` folders hold the analysis code that was run from the results folders. Code files that contained patient identifiers are redacted copies (see below). |
| [`protocol/`](protocol/) | Copies of the frozen records: the protocol texts of every version, the amendments and addenda, the freeze and hash records, the locks of every stage, the frozen code archives, the frozen decision thresholds, the operational specifications and implementation notes, and the SHA-256 lists of the frozen models. Files without patient identifiers are byte-identical copies; the others are redacted copies. [`protocol/PROTOCOL_HASHES.md`](protocol/PROTOCOL_HASHES.md) describes each file and gives the SHA-256 of each original file and of the cited files that are not included. |
| [`results/`](results/) | Aggregate result tables behind the paper's tables (no patient rows). |
| [`environment/`](environment/) | Package versions of each computing environment, as recorded during the study ([environment/README.md](environment/README.md)). |
| [`docs/`](docs/) | [NAME_MAP.md](docs/NAME_MAP.md) (internal names and paper terms), [RUN.md](docs/RUN.md) (order of execution and inputs), [DATA_ACCESS.md](docs/DATA_ACCESS.md) (where to obtain the data). |

**Not in this repository:** no imaging data, masks, labels or clinical tables; no model weights; no per-patient files
(predictions, features, results or split membership); no logs; not the patient-level split, and not the original
versions of the redacted files. The data must be obtained from their providers
([docs/DATA_ACCESS.md](docs/DATA_ACCESS.md)).

**Segmentation models.** The training code of the segmentation models is not in this repository either: the five
nnU-Net fold models and the independent nnU-Net were trained with the earlier segmentation study's own code and its
own copy of nnU-Net v2. The SHA-256 values of the trained models are listed in
[protocol/paper2_final_bundle/inputs/nnunet_sha256.json](protocol/paper2_final_bundle/inputs/nnunet_sha256.json). The
code that predicts and uses the masks of the independent nnU-Net is included: mainly
`code/paper2_radiogenomics/lambda_amend/g12/masks_indep.py` and `detinf.py` (development patients) and
`code/paper2_radiogenomics/lambda_final/fin/a1_masks.py` and `conds.py` (final evaluation); the full list is in
[docs/RUN.md](docs/RUN.md), step 4.2.

The code keeps its internal names (for example Gate 0, Stage 6, Phase A), because the recorded paths and SHA-256 values
depend on them. [docs/NAME_MAP.md](docs/NAME_MAP.md) maps each internal name to the term used in the paper.

## Redacted copies

Many frozen records (protocol texts, amendments and addenda, frozen code archives) and some code files name
individual patients or examinations. In this repository they are copies in which every patient identifier is
replaced by a code: `PID0001`,
`PID0002`, ... for patients and `EXAM0001`, ... for examination identifiers that differ from the patient identifier.
The same identifier has the same code in every file, and nothing else is changed. The table from identifiers to
codes is not published.

[protocol/REDACTIONS.md](protocol/REDACTIONS.md) lists every redacted copy with the SHA-256 of the original file, the
SHA-256 of the copy and the number of replacements. The original files can be checked against these SHA-256 values;
they are available from the corresponding author on reasonable request, subject to the dataset usage agreements.

## Data and split

The imaging data and labels are not included and must be obtained from their providers
([docs/DATA_ACCESS.md](docs/DATA_ACCESS.md)). UCSF-ALPTDG is distributed under a data use agreement. The
patient-level split and the original frozen files are available from the corresponding author on reasonable request,
subject to the dataset usage agreements.

## Verifying the frozen files

From the repository root:

```
shasum -a 256 -c protocol/SHA256SUMS.txt
```

Every line must end in `OK`. This list gives the SHA-256 of the files as they are in this repository. Where the paper
or its supplement cites the SHA-256 of a frozen file, that value is listed as the SHA-256 of the original file in
[protocol/PROTOCOL_HASHES.md](protocol/PROTOCOL_HASHES.md) or [protocol/REDACTIONS.md](protocol/REDACTIONS.md); for a
byte-identical copy it is also the value in `SHA256SUMS.txt`.

## Citation

If you use this code, please cite the paper (full reference to be completed after acceptance):

> Amel Omri, Khaoula ElBedoui, Giansalvo Cirrincione, Safya Belghith. Beyond Age and AUROC: Evaluating IDH Prediction
> from Post-Treatment Glioma MRI under Domain Shift and Segmentation Errors. Manuscript submitted.

and this repository: https://github.com/amelomri/posttreatment-mri-idh (versioned archive: https://doi.org/10.5281/zenodo.25835761). Citation metadata are in
[CITATION.cff](CITATION.cff).

## Licence

MIT, see [LICENSE](LICENSE). The datasets are subject to their own terms ([docs/DATA_ACCESS.md](docs/DATA_ACCESS.md)).
