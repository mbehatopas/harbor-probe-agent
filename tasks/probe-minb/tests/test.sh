#!/bin/bash
mkdir -p /logs/verifier
if [ -f hello.txt ]; then echo 1 > /logs/verifier/reward.txt; else echo 0 > /logs/verifier/reward.txt; fi
cat probe.json 2>/dev/null || true
