# Software environments

Package lists recorded during the study (`pip freeze` on the cloud instances, `uv pip freeze` on the analysis
computer). They are given as recorded; they were not re-tested in a new installation.

| File | Used for | Main versions |
|---|---|---|
| [requirements-deep.txt](requirements-deep.txt) | Every GPU run: development stage, final model specification, segmentation-robustness amendment (including the independent nnU-Net), Phase A of the final evaluation, ablations | Python 3.10, PyTorch 2.7.0 (CUDA 12.6), MONAI 1.5.2, nnU-Net v2 (nnunetv2 2.8.0), scikit-learn 1.5.2 |
| [requirements-radiomics.txt](requirements-radiomics.txt) | Radiomics feasibility analysis and radiomics features of the final evaluation (cloud) | scikit-learn 1.5.2, XGBoost 2.1.4, TabPFN 2.0.9, PyRadiomics 3.1.0 (commit 6a761c4), PyTorch 2.7.0 |
| [requirements-analysis-local.txt](requirements-analysis-local.txt) | Analyses on the local computer (CPU): Phase B, classical refits, second-stage models, post hoc analyses, figures | Python 3.10, scikit-learn 1.5.2, XGBoost 2.1.4, TabPFN 2.0.9, PyRadiomics 3.1.0 (commit 6a761c4), PyTorch 2.7.0 |
| [requirements-segmentation-baseline.txt](requirements-segmentation-baseline.txt) | Segmentation baseline (the five nnU-Net v2 fold models of the earlier study) | not recorded |

GPU: NVIDIA A100-SXM4-40GB. TabPFN needs its model weights, which its authors distribute under their own licence.
