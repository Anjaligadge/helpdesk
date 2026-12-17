"""Script detection (Unicode ranges). Language for Latin text is decided by the model."""
from __future__ import annotations

from dataclasses import dataclass

from .text import count_scripts

SCRIPT_LANGUAGE = {"devanagari": "hi", "bengali": "bn"}


@dataclass(frozen=True)
class ScriptResult:
    script: str | None        # devanagari | bengali | latin | None when there are no letters
    share: float              # share of letters written in that script


def detect_script(text: str) -> ScriptResult:
    counts = count_scripts(text)
    total = sum(counts.values())
    if total == 0:
        return ScriptResult(None, 0.0)
    script = max(counts, key=counts.get)
    return ScriptResult(script, counts[script] / total)
