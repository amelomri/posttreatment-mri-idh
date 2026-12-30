#!/usr/bin/env bash
# On the instance (started by go_backup.sh): hashes the files of the backup manifest on amel-filesystem, READ ONLY.
# Only paths of the fixed checkpoint patterns are read (any other path is refused and not opened); nothing is written
# on amel-filesystem. Output (instance disk): one line per manifest row: path, frozen SHA-256, SHA-256 found, bytes, ok.
#   bash check_BK.sh <manifest.tsv> <out.tsv>
M="${1:?manifest}"; OUT="${2:?output}"
FS="$HOME/amel-filesystem"
W="$(dirname "$OUT")"
DEEP='^paper2/(gate12|gate12w|stage6|stage6w)/runs/[A-Za-z0-9_]+/jobs/train__(armA|armC|robust|imaging_only|multitask)__true__f[0-4]_s[0-2]/best\.pt$'
NNS='brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres'
NN=" $NNS/fold_0/checkpoint_final.pth $NNS/fold_1/checkpoint_final.pth $NNS/fold_2/checkpoint_final.pth $NNS/fold_3/checkpoint_final.pth $NNS/fold_4/checkpoint_final.pth paper2/amend/nnunet_runs/nnunet_20261204_2303/model/fold_all/checkpoint_final.pth "
printf "path\tsha256_frozen\tsha256_found\tbytes\tok\n" > "$OUT.tmp"
n=0
while IFS=$'\t' read -r p h _ _; do
  [[ "$p" == path ]] && continue
  n=$((n + 1))
  touch "$W/ALIVE"
  if ! [[ "$p" =~ $DEEP || "$NN" == *" $p "* ]]; then
    printf "%s\t%s\trefused\t-\tno\n" "$p" "$h" >> "$OUT.tmp"; echo "[$n] REFUSED (not a checkpoint path): $p"; continue
  fi
  f="$FS/$p"
  if [[ ! -f "$f" ]]; then
    printf "%s\t%s\tmissing\t-\tno\n" "$p" "$h" >> "$OUT.tmp"; echo "[$n] MISSING: $p"; continue
  fi
  real=$(readlink -f "$f")
  if [[ "$real" != "$(readlink -f "$FS")"/* ]]; then
    printf "%s\t%s\toutside:%s\t-\tno\n" "$p" "$h" "$real" >> "$OUT.tmp"; echo "[$n] REFUSED (link outside amel-filesystem): $p"; continue
  fi
  got=$(sha256sum "$f" | cut -c1-64)
  b=$(stat -c %s "$f")
  ok=no; [[ "$got" == "$h" ]] && ok=yes
  printf "%s\t%s\t%s\t%s\t%s\n" "$p" "$h" "$got" "$b" "$ok" >> "$OUT.tmp"
  echo "[$n] $ok $(( b / 1000000 )) MB $p"
done < "$M"
mv "$OUT.tmp" "$OUT"
