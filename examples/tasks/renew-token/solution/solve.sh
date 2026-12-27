#!/bin/bash
set -euo pipefail
python3 -c 'import json; print(json.load(open("/app/token.json"))["user"])' > /app/user.txt
