"""Small text helpers shared by training and prediction."""
from __future__ import annotations

import re
import unicodedata

# U+0964/U+0965 (the danda "।") are used in both Hindi and Bangla, so they are left out.
DEVANAGARI = re.compile(r"[ऀ-ॣ०-ॿ]")
BENGALI = re.compile(r"[ঀ-৿]")
LATIN = re.compile(r"[A-Za-z]")


def normalise(text: str) -> str:
    """Unicode NFC so that the same Hindi/Bangla word always has the same bytes."""
    return unicodedata.normalize("NFC", text).strip()


def count_scripts(text: str) -> dict[str, int]:
    return {
        "devanagari": len(DEVANAGARI.findall(text)),
        "bengali": len(BENGALI.findall(text)),
        "latin": len(LATIN.findall(text)),
    }
