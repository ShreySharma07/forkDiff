#!/bin/bash
set -euo pipefail
# Planted defect: grep needs -i here, so this counts 1 line instead of 3.
grep -c ERROR /app/server.log > /app/count.txt
