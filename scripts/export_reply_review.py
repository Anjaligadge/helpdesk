"""Write the 20 reply drafts a native speaker should review: docs/reply_review.csv

Four forms (Hindi, Hinglish, Bangla, Banglish) times five categories. Each row has empty
"reviewer_fix" and "ok" columns for the reviewer. Run:  python scripts/export_reply_review.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.drafts import template_draft  # noqa: E402
from app.models import CATEGORIES  # noqa: E402

FORMS = [("hi", "devanagari", "Hindi"), ("hi", "latin", "Hinglish"),
         ("bn", "bengali", "Bangla"), ("bn", "latin", "Banglish")]


def main() -> None:
    ticket_args = dict(customer_name="Rahul", number="HD-000123")
    path = ROOT / "docs" / "reply_review.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["no", "form", "category", "draft_reply", "ok (yes/no)", "reviewer_fix", "reviewer_name"])
        n = 0
        for language, script, label in FORMS:
            for category in CATEGORIES:
                n += 1
                ticket = SimpleNamespace(language=language, script=script, category=category, **ticket_args)
                writer.writerow([n, label, category, template_draft(ticket), "", "", ""])
    print(f"Wrote {n} drafts to {path}")


if __name__ == "__main__":
    main()
