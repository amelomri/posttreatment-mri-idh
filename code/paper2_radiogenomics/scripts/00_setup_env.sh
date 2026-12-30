#!/usr/bin/env bash
# Step 0, on the Lambda instance, at the start of EVERY session (the instance home is wiped at termination; the
# project, data and work/ live on the persistent filesystem). Safe to re-run: each part is skipped when done.
#   1. Python env in ~/venvs/paper2 on top of Lambda Stack's PyTorch (torch is NOT pip-installed) + PyRadiomics
#   2. the five V1 fold checkpoints, COPIED (never moved) from Paper 1's md5-verified copies on the filesystem
#   3. checks: GPU, BraTS 2024 reference masks (step 5), data folders, free space
source "$(dirname "$0")/common.sh"
V1_SRC="${V1_SRC:-$FS/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres}"
BRATS_LABELS="${BRATS_LABELS:-$FS/brats/nnunet_data/nnUNet_preprocessed/Dataset902_BraTS2024Post/gt_segmentations}"

echo "== 1. Python environment ($VENV)"
if [[ ! -f "$VENV/.paper2_ok" ]]; then          # marker written only after a complete install (else: install again)
  python3 -m venv --system-site-packages "$VENV"
  "$VENV/bin/pip" install -q -U pip
  # numpy<2: the same pin as Paper 1's working Lambda environment (Lambda Stack's torch next to numpy 1.x)
  "$VENV/bin/pip" install -q -r requirements.txt "numpy<2"
  # PyRadiomics (B2) 3.1.0, the release tag: the current GitHub version requires numpy>=2 and cannot be installed next
  # to numpy<2 (found in the local test, tests/local). It compiles a C extension: needs the Python headers.
  python3 -c "import os, sys, sysconfig; sys.exit(not os.path.exists(os.path.join(sysconfig.get_paths()['include'], 'Python.h')))" \
    || sudo apt-get install -y -qq python3-dev
  "$VENV/bin/pip" install -q "numpy<2" "git+https://github.com/AIM-Harvard/pyradiomics.git@v3.1.0"
  touch "$VENV/.paper2_ok"
fi
PY="$VENV/bin/python"
$PY -c "import torch, nnunetv2, radiomics; g = torch.cuda.is_available(); \
print('   torch', torch.__version__, '| cuda', g, '|', torch.cuda.get_device_name(0) if g else 'NO GPU')"

echo "== 2. V1 checkpoints -> models/nnunet_v1/fold_k (copies, md5 = the list of Paper 1's upload)"
declare -A MD5=([0]=1bcedf5b87f3f6f2d49190c622b0d359 [1]=947dc97d0564398de9c4764ce4befc62
                [2]=27790020ae4343ce99ca0406f2274efd [3]=d63b3b11d8f3ed853826cba7aaebb4ea
                [4]=42e19f1b9dcec8d908404306bf9e54b2)
for k in 0 1 2 3 4; do
  dst="models/nnunet_v1/fold_$k/checkpoint_final.pth"
  if [[ ! -f "$dst" ]]; then
    mkdir -p "$(dirname "$dst")"
    cp "$V1_SRC/fold_$k/checkpoint_final.pth" "$dst"
  fi
  got=$(md5sum "$dst" | cut -d' ' -f1)
  if [[ "$got" == "${MD5[$k]}" ]]; then echo "   fold_$k OK"
  else echo "   fold_$k MD5 MISMATCH ($got): delete $dst and re-run"; exit 1; fi
done
cmp -s models/nnunet_v1/plans.json "$V1_SRC/plans.json" && echo "   plans.json identical to V1" \
  || { echo "   plans.json DIFFERS from $V1_SRC/plans.json"; exit 1; }

echo "== 3. checks"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | sed 's/^/   GPU: /'
n=$(find "$BRATS_LABELS" -maxdepth 1 -name 'BraTS-GLI-*.nii.gz' 2>/dev/null | wc -l)
echo "   BraTS 2024 reference masks: $n (expected 1350) in $BRATS_LABELS"
ROOT=$($PY -c "from radiogenomics.io_utils import paths; print(paths()['data_root'])")
for c in UCSF-PDGM UCSF-ALPTDG UCSD-PTGBM; do
  printf "   %-12s %5s case folders in %s\n" "$c" "$(find "$ROOT/$c" -mindepth 1 -maxdepth 1 -xtype d 2>/dev/null | wc -l)" "$ROOT/$c"
done
df -h "$FS/" | tail -1 | awk '{print "   filesystem: " $3 " used"}'
echo "ready. Python for all steps: $PY (the scripts pick it up automatically)"
