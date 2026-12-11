#!/bin/sh
# Opens the EvalHub page; starts the server first when none is running for this folder.
cd "$(dirname "$0")/.." || exit 1
if [ -x ".venv-window/bin/python" ]; then PY=".venv-window/bin/python"; else PY="python3"; fi
nohup "$PY" -m evaluation.core.server >/dev/null 2>&1 &
