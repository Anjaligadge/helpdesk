#!/usr/bin/env python3
"""One-command installer. Works the same on Windows, Mac and Linux.

    python install.py              install, then load demo agents and 60 demo tickets
    python install.py --no-demo    install with only an empty helpdesk and one admin
    python install.py --dev        also install the test tools (pytest)

It creates a private Python environment in the .venv folder, installs the packages from
requirements.txt, and runs `python -m app.cli setup`. Nothing is installed outside this folder.
"""
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def run(*command: str) -> None:
    result = subprocess.run([str(c) for c in command], cwd=ROOT)
    if result.returncode != 0:
        sys.exit(f"\nThis step failed: {' '.join(str(c) for c in command)}\nRead the message above it, fix the problem and run the installer again.")


def main() -> None:
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 or newer is needed. This is Python {sys.version_info.major}.{sys.version_info.minor}.")

    args = sys.argv[1:]
    unknown = [a for a in args if a not in ("--no-demo", "--dev")]
    if unknown:
        sys.exit(f"Unknown option {unknown[0]}. Use --no-demo or --dev.")

    if not venv_python().exists():
        print("Creating the Python environment in .venv ...")
        venv.create(VENV, with_pip=True)
    print("Installing packages (this can take a few minutes the first time) ...")
    run(venv_python(), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r",
        "requirements-dev.txt" if "--dev" in args else "requirements.txt")

    run(venv_python(), "-m", "app.cli", "setup", *([] if "--no-demo" in args else ["--demo"]))


if __name__ == "__main__":
    main()
