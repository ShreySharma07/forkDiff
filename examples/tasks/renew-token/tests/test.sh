#!/bin/bash
# check.py lives in /tests, so Python never imports modules from /app.
if python3 /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
