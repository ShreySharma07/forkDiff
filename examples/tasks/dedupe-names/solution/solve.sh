#!/bin/bash
set -euo pipefail
# Planted defect: a set has no order, and Python randomises string hashes per process.
python3 -c 'print("\n".join(set(open("/app/names.txt").read().split())))' > /app/unique.txt
