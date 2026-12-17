#!/usr/bin/env python3
"""Start the helpdesk:  python run.py   (options: --host 0.0.0.0, --port 8080)"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

if not PYTHON.exists():
    sys.exit("The helpdesk is not installed yet. Run:  python install.py")

try:
    sys.exit(subprocess.call([str(PYTHON), "-m", "app.cli", "serve", *sys.argv[1:]], cwd=ROOT))
except KeyboardInterrupt:
    print("\nStopped.")
