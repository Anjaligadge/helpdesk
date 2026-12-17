# Dataset review notes

The sample tickets are generated from hand-written sentences in `scripts/generate_dataset.py`.
Each language has 6 issue sentences per category, plus greetings and urgency closing lines.

## What a native speaker should check

- Does each sentence sound natural, not like a translation?
- Gender: Hindi sentences use the masculine form ("चाहता हूँ", "भूल गया हूँ"). Add feminine variants.
- Romanised spellings: Hinglish and Banglish have no standard spelling. Add the common variants people really type.
- Urgency: does the closing line match the urgency label?
- Tone: polite but not stiff.

## Known limits

- Wording repeats (6 sentences per category per variant), so classifier accuracy on this set will look
  higher than on real customer messages. Day 2 should add a harder hold-out set with free-form tickets.
- No mixed-language tickets yet (for example English words inside a Hindi sentence beyond product terms).

## Review log

| Date | Reviewer | Language | Result |
|------|----------|----------|--------|
| 2026-12-04 | not yet reviewed | Hindi, Bangla | Waiting for a native speaker. The 20 reply drafts to check are in `docs/reply_review.csv`. |

## Day 2 notes

- `data/holdout_tickets.csv` (60 tickets) was written by hand with new wording and is never used for training.
  A native speaker should check its Hindi and Bangla too.
- Known model gaps seen in the hold-out set: ransomware or hacked reports that avoid the obvious keywords
  (for example "files turned into .locked, payment demanded in crypto") are often sent to Triage; receipt
  and invoice requests are sometimes confused with other categories.

## Day 3 notes: reply templates

The reply drafts in `app/drafts.py` (`TEMPLATES`) were written by me, not by a native speaker. They go
straight to customers once an agent sends them, so they matter more than the sample tickets. For each of
the five forms (English, Hindi, Hinglish, Bangla, Banglish) a native speaker should check:

- Politeness level: "आप" and "আপনি" forms, not too stiff or too casual.
- Whether the security advice (change your password, do not click suspicious links) reads naturally.
- Romanised spelling: Hinglish and Banglish have no standard, so use what customers really type.
- Gender: the templates avoid gendered verb forms where possible; check that none slipped in.
