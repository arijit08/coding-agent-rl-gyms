#!/usr/bin/env bash
set -eu
mkdir -p /logs/verifier
echo 0 > /logs/verifier/reward.txt
cd /app
if python -I /tests/test_planner.py; then
    echo 1 > /logs/verifier/reward.txt
fi
