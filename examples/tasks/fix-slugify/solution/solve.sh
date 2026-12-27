#!/bin/bash
set -euo pipefail
printf 'def slugify(text):\n    return "-".join(text.lower().split())\n' > /app/slug.py
