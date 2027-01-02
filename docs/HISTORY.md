# Unseen Ledger history (moved out of AGENTS.md)

## 2026-12-30: why format v2
Shorts 1-13 (45-50 s, spoken brand line at 9 s, dark frame with one emoji, company-accounts angle) got 3-248
views. Near-1M Shorts in the niche (see docs/V2_STUDY.md) do the opposite.

## 2026-12-23: the Costco Short was lost
The Costco Short e-yJ8AT03os (most views) was gone by Dec 23; since then no video at 100+ views is deleted.

## 2026-12-27 to 2027-01-01: Claude reviewed every gate round
Each gate 1 round used three Claude reviewers (about 470k tokens a round); passing Shorts needed 4-13 rounds.
From 2027-01-02 rounds run on free models (ledger/free_review.py) and Claude makes one final check.

## 2027-01-02: duplicate ideas found after the fact
The title check missed the same idea told again with a new brand: Rolex and Hermès (scarcity), Starbucks and
Berkshire (holding other people's money). ledger/concepts.py now blocks this before any round.
