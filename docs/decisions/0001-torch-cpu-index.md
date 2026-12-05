# 0001 - Resolve torch +cpu pins from the PyTorch CPU index (T-CPU-01)

Status: accepted

## Problem
`pip install -r backend/requirements.txt` on the server fails with
`No matching distribution found for torch==2.13.0+cpu`. The `+cpu` local
version is not on PyPI; it exists only on https://download.pytorch.org/whl/cpu.
requirements.txt pinned it but only requirements/torch-cpu.txt (a separate,
earlier step) set that index.

## Decision
Add `--extra-index-url https://download.pytorch.org/whl/cpu` as the first line
of backend/requirements.txt. A single plain `pip install -r` now resolves the
pins. The `torch-cpu.txt` file stays for the Docker build, which installs it
first with `--index-url`.

Alternative rejected: removing torch from requirements.txt. It would let
docling/easyocr pull the GPU build (about 3.4G of nvidia-* and triton) unless
the extra step is always run, which is how the server broke.

## CI
CI filters torch and torchvision out of requirements.txt before installing
(.github/workflows/ci.yml), so it is not affected.

## Risks
- The PyTorch index must publish a wheel for the server's Python. The
  torch-cpu.txt note lists cp311/cp312 only. If the server venv is Python 3.10,
  the install still fails; use Python 3.11 or 3.12 (as in the Dockerfile and CI).
- `--extra-index-url` lets pip consider the PyTorch index for every package.
  Other pins resolve from PyPI as before; only `+cpu` versions exist there.
