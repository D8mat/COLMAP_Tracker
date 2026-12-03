#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Use a native Apple Silicon terminal.'; exit 1
fi
[[ -x .venv-macos/bin/python ]] || { echo 'Run Setup_macOS.command first.'; exit 1; }
.venv-macos/bin/python app/ai_setup.py
