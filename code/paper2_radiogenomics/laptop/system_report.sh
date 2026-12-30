#!/usr/bin/env bash
# Laptop facts for the Gate 0 plan: CPU cores, RAM, free disk, GPU memory, disk encryption. Changes nothing.
#   bash laptop/system_report.sh [data folder, default ~/paper2_data]
D="${1:-$HOME/paper2_data}"; mkdir -p "$D"
echo "== system";  uname -srm; grep -m1 PRETTY_NAME /etc/os-release 2>/dev/null; grep -qi microsoft /proc/version 2>/dev/null && echo "running in WSL2"
echo "== CPU";     echo "logical cores: $(nproc)"; lscpu 2>/dev/null | grep -E "Model name|Core\(s\) per socket|Thread\(s\) per core" | sed 's/  */ /g'
echo "== RAM";     free -g | awk 'NR<=2'
echo "== disk (data folder $D and project)"; df -h "$D" "$(dirname "$0")/.." | awk 'NR==1 || !seen[$0]++'
echo "== GPU";     command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader \
                   || echo "nvidia-smi not found (not needed for Gate 0)"
echo "== encryption"
if grep -qi microsoft /proc/version 2>/dev/null; then
  # WSL2 files live in a virtual disk on C:, protected by BitLocker / Device Encryption if C: is
  p=$(powershell.exe -NoProfile -Command "(New-Object -ComObject Shell.Application).NameSpace('C:').Self.ExtendedProperty('System.Volume.BitLockerProtection')" 2>/dev/null | tr -d '\r')
  case "$p" in 1|3|5) echo "C: BitLocker ON (code $p)";; 2) echo "C: BitLocker OFF: turn on BitLocker / Device encryption before copying UCSF-ALPTDG";;
               *) echo "C: BitLocker status unknown ($p): check Settings > Privacy & security > Device encryption";; esac
else
  src=$(df --output=source "$D" | tail -1)
  if lsblk -no TYPE,NAME 2>/dev/null | grep -q '^crypt'; then echo "LUKS-encrypted volume present:"; lsblk -o NAME,TYPE,MOUNTPOINT | grep -B1 -A2 crypt
  else echo "no LUKS volume found for $src: the data must be on an encrypted disk (UCSF-ALPTDG data use agreement)"; fi
fi
echo "== Python";  ls "$HOME/venvs/paper2/bin/python" >/dev/null 2>&1 && "$HOME/venvs/paper2/bin/python" --version || echo "env not set up yet (laptop/setup_laptop.sh)"
