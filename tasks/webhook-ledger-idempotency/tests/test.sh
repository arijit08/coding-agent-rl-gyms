#!/usr/bin/env bash
set -u

mkdir -p /logs/verifier
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v pytest >/dev/null 2>&1; then
    RUNNER=(pytest "${SCRIPT_DIR}/test_outputs.py" -v)
else
    RUNNER=(python3 "${SCRIPT_DIR}/test_outputs.py")
fi

if "${RUNNER[@]}"; then
    echo 1 > /logs/verifier/reward.txt
    exit 0
else
    echo 0 > /logs/verifier/reward.txt
    exit 0
fi
