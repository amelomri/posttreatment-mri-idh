# Software environments

Package lists recorded during the study (`pip freeze` on the cloud instances, `uv pip freeze` on the analysis
computer). They are given as recorded. How each stage built its environment is in
[docs/RUN.md](../docs/RUN.md#installing-the-environments).

| File | Used for | Main versions |
|---|---|---|
| [requirements-deep.txt](requirements-deep.txt) | Every GPU run of the study's own code: development stage, final model specification, segmentation-robustness amendment (deterministic re-inference, and the masks predicted with the independent nnU-Net), Phase A of the final evaluation, ablations | Python 3.10, PyTorch 2.7.0 (CUDA 12.6), MONAI 1.5.2, nnU-Net v2 (nnunetv2 2.8.0), scikit-learn 1.5.2 |
| [requirements-radiomics.txt](requirements-radiomics.txt) | Radiomics feasibility analysis and radiomics features of the final evaluation (cloud). A record only: it cannot be installed with pip as it is (see below) | scikit-learn 1.5.2, XGBoost 2.1.4, TabPFN 2.0.9, PyRadiomics 3.1.0 (commit 6a761c4), PyTorch 2.7.0 |
| [requirements-analysis-local.txt](requirements-analysis-local.txt) | Analyses on the local computer (CPU): local steps of the radiomics feasibility analysis, Phase B, classical refits, second-stage models, post hoc analyses, figures. Also the file to use to reproduce the radiomics environment | Python 3.10, scikit-learn 1.5.2, XGBoost 2.1.4, TabPFN 2.0.9, PyRadiomics 3.1.0 (commit 6a761c4), PyTorch 2.7.0 |
| [requirements-segmentation-baseline.txt](requirements-segmentation-baseline.txt) | Segmentation baseline (the five nnU-Net v2 fold models of the earlier study) | not recorded |
| (no file) | Training of the independent nnU-Net (segmentation-robustness amendment) | not recorded; trained with the earlier segmentation study's own copy of nnU-Net v2 (see below) |

GPU: NVIDIA A100-SXM4-40GB.

## Independent nnU-Net

The independent nnU-Net was not trained in the environment of `requirements-deep.txt`. It was trained with the
earlier segmentation study's own copy of nnU-Net v2 and that study's training code.
`code/paper2_radiogenomics/lambda_amend/nnunet/run_nnunet.sh` (lines 56-61) copies the earlier study's
`brats_pipeline` and `nnUNet-master` folders. It then builds a virtual environment on the cloud image's system
packages (`--system-site-packages`, so PyTorch came from the image). Into that environment it installs the earlier
study's copy of nnU-Net v2 (editable), `numpy<2`, `monai==1.5.1`, `edt` and `nibabel`.
`lambda_amend/nnunet/train_all.py` then trains the model with the earlier study's launcher and its trainer
`nnUNetTrainer_BratsV1`. No package list of this environment was recorded, and the earlier study's code is not in
this repository. The SHA-256 of the trained model is in
[protocol/paper2_final_bundle/inputs/nnunet_sha256.json](../protocol/paper2_final_bundle/inputs/nnunet_sha256.json)
(entry `independent`; weights not included).

The masks of the independent model were predicted with this study's own code (`g12.masks_indep`, `fin/a1_masks.py`)
in the environment of `requirements-deep.txt` (nnunetv2 2.8.0). The header of `requirements-deep.txt`, a recorded file
left unchanged, says "including the independent nnU-Net". This holds for the prediction of its masks, not for its
training.

## requirements-radiomics.txt is a record, not an installable list

This file records the cloud environment of the radiomics steps. That environment was built on the cloud image's system
packages (`--system-site-packages`, `code/paper2_radiogenomics/lambda_gate0/remote/setup_env.sh`). The list therefore
also contains Ubuntu system packages and Linux/CUDA-only packages, some of which are not on PyPI, so it cannot be
installed with pip as it is. To reproduce the radiomics environment, use
[requirements-analysis-local.txt](requirements-analysis-local.txt). It pins the same versions of scikit-learn,
XGBoost, TabPFN, PyRadiomics, PyTorch and NumPy.

## Installing from these lists

- **GPU (Linux, CUDA 12.6), `requirements-deep.txt`.** Install PyTorch first from the PyTorch index, as the file's
  header says, then the list:
  `pip install torch==2.7.0 torchvision==0.22.0 --index-url https://download.pytorch.org/whl/cu126`, then
  `pip install -r requirements-deep.txt`.
- **CPU only, `requirements-deep.txt`.** Remove the 14 `nvidia-*` lines and the `triton` line. Replace
  `torch==2.7.0+cu126` and `torchvision==0.22.0+cu126` with `torch==2.7.0` and `torchvision==0.22.0` from PyPI.
- **Local analysis, `requirements-analysis-local.txt`.** Use Python 3.10 and run
  `pip install -r requirements-analysis-local.txt`. On macOS, XGBoost needs the OpenMP runtime (`brew install libomp`,
  as in `lambda_gate0/mac/setup_mac_env.sh`).
- **Separate environments.** Install `requirements-deep.txt` and `requirements-analysis-local.txt` in two separate
  environments. They pin different versions of `huggingface_hub` and `matplotlib`.

The study did not re-test these lists in a new installation. In a later check on a CPU-only computer (macOS, Python
3.10), each of the CPU variant of `requirements-deep.txt` and `requirements-analysis-local.txt` installed in a new
virtual environment, and `pip check` was clean.

## TabPFN weights

TabPFN 2.0.9 is used with its default model: `TabPFNClassifier(device=..., random_state=seed)`, in
`code/paper2_radiogenomics/lambda_gate0/g0/models.py` lines 69-71. On first use it downloads its classifier weights,
`tabpfn-v2-classifier.ckpt`, into its cache folder. On the analysis computer that folder was
`~/Library/Caches/tabpfn/`. The weights are distributed by their authors under their own licence and are not
included. The SHA-256 of the copy on the analysis computer is
`f65a35685aeef42e31b796d9bfa34e68d6fc780bc98e7bff7763802964cf435f`. That copy is dated 29 Nov 2026; its SHA-256 was
computed afterwards and was not recorded during the study.
