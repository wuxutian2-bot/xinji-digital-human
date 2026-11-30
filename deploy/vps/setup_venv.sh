#!/usr/bin/env bash
set -euo pipefail
umask 027
cd /opt/xinji
export PIP_DISABLE_PIP_VERSION_CHECK=1

python3.12 -m venv .venv
python=.venv/bin/python
# requirements.txt contains explicit CUDA dependencies in the cross-platform lock.
# Resolve the same Linux torch version on the CPU index and constrain subsequent installs.
torch_version=$(sed -nE '/^torch==.*sys_platform != .darwin./s/^torch==([^ ]+).*/\1/p' requirements.txt)
[[ "$torch_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    echo "Cannot determine the pinned Linux torch version." >&2
    exit 1
}

cpu_requirements=$(mktemp .venv/requirements-cpu.XXXXXX)
cpu_constraint=$(mktemp .venv/torch-cpu.XXXXXX)
trap 'rm -f -- "$cpu_requirements" "$cpu_constraint"' EXIT
awk '!/^(cuda[-_]|nvidia[-_]|triton==)/' requirements.txt > "$cpu_requirements"
printf 'torch==%s+cpu\n' "$torch_version" > "$cpu_constraint"

"$python" -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch==${torch_version}+cpu"
"$python" -m pip install --no-cache-dir -c "$cpu_constraint" -r "$cpu_requirements"
"$python" -m pip check
"$python" - <<'PY'
from importlib.metadata import distributions
import torch

cuda_packages = [
    dist.metadata["Name"]
    for dist in distributions()
    if dist.metadata["Name"].lower().replace("_", "-").startswith(("cuda-", "nvidia-", "triton"))
]
if torch.version.cuda is not None or cuda_packages:
    raise SystemExit("CUDA packages found. Use a fresh virtual environment for the CPU deployment.")
print(f"CPU PyTorch ready: {torch.__version__}")
PY
