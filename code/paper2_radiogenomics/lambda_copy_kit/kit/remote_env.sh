#!/usr/bin/env bash
# On the instance (started by copykit.py): environment snapshot, printed to stdout. Reads only system information and
# the Python environments found on amel-filesystem (pyvenv.cfg folders); opens no data file.
# The final evaluation does not keep a Python environment on amel-filesystem: each instance builds it at start from the
# pinned requirement files of the frozen kits (paper2/*/code/..., copied in tier 2). This snapshot records the copy
# instance and any environment that does exist on amel-filesystem.
echo "# Environment snapshot $(date '+%F %T %Z')"
echo "## host"; uname -a; cat /etc/os-release 2>/dev/null | head -4
echo "## GPU / driver / CUDA"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv 2>/dev/null || echo "(no nvidia-smi: no GPU on this instance type)"
nvidia-smi 2>/dev/null | head -4
nvcc --version 2>/dev/null | tail -2 || true
echo "## system Python"
python3 -V 2>&1
python3 -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda, 'cudnn', torch.backends.cudnn.version())" 2>/dev/null || echo "(no torch in the system Python)"
echo "## system pip freeze"
python3 -m pip freeze 2>/dev/null || echo "(pip not available)"
echo "## Python environments on amel-filesystem (pyvenv.cfg)"
find ~/amel-filesystem -name pyvenv.cfg -not -path '*/proc/*' 2>/dev/null | while read -r cfg; do
  v=$(dirname "$cfg"); echo "### $v"; cat "$cfg"
  [[ -x "$v/bin/python" ]] && "$v/bin/python" -m pip freeze 2>/dev/null
done
echo "## containers on amel-filesystem (*.sif, *.simg)"
find ~/amel-filesystem \( -name '*.sif' -o -name '*.simg' \) -printf '%s %p\n' 2>/dev/null
echo "## top-level folders of amel-filesystem (sizes)"
du -s --block-size=1M ~/amel-filesystem/* ~/amel-filesystem/paper2/* 2>/dev/null
echo "# end"
