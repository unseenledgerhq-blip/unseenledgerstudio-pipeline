# How to write an Unseen Ledger script (used by ledger/refill.py)

## Shape (JSON keys)
id, title, description, tags, scenes. (module, place, narrator and sources are filled in by code.)
- title: "<topic keyword> <hooky claim> #<brand> #business": open with the topic people search for (one of
  your tags, not the brand), the brand after it only if it fits, 50 characters or fewer before the hashtags
  (e.g. "Hot Dog Prices: Why Costco Never Raises Them #costco #business").
- description: 2 short sentences that tease the mechanic. Sources are added by code.
- tags: 6-9 lowercase search words (company, industry, "business", "money", "shorts").

## Facts (non-negotiable)
- Use ONLY the figures on the fact sheet, written exactly as given ("say" form in lines, "on_screen" form on
  screen). Every other number is rejected, so do not round differently, add, multiply or invent figures.
  Counting words like "two" or "one in four" are fine only when they come from the sheet's numbers.
- Besides the figures, the only thing you may state about the company is what it sells (given). Explain the
  business model in general terms ("a business like this...") rather than inventing company history, people,
  products, rankings or rival comparisons.

## Writing
- 6 to 8 scenes, 55-66 spoken words total (20-25 seconds; 2026-12-27: shorter Shorts get watched to the end and
  replayed; the brand and follow lines count). Lines 4-12 words, plain English, punchy, one idea each, no jargon
  without a plain explanation in the same line. Every line earns its place.
- Scene 1 `l_hook`: the first line opens ON the number or the twist, in its first 3 words (said inside the first
  second), 10 words or fewer, no warm-up ("Did you know", "Here's", "Today"): "$8.2 billion. Amex paid Delta that."
  Do not give away the answer
  in scene 1: say the shocking fact and the question it raises; the reveal comes after scene 2, around second 8. Fields: emoji, tag (a short
  figure, at most 6 characters, like "$1.2B" or "92%"), pill (optional, short), stamp (2-3 words).
- Scene 2 `l_brand` with exactly one line: "This is Unseen Ledger, where we follow the money."
- Last scene `l_payoff`: emoji, card (2-3 words), answer (the strategic "why" in 3-5 words), "follow":
  "FOLLOW UNSEEN LEDGER", then the line "Follow Unseen Ledger for more.", then ONE loop line (12 words or fewer)
  that repeats the hook's number or key word and runs straight back into the first line, so a replay feels like
  one story (e.g. hook "$8.2 billion. Amex paid Delta that." -> loop "So who really pays that $8.2 billion?").
- Middle scenes, use at least 4 different ones and build a real mechanic:
  - `l_bars`: header, left {value, label, emoji}, right {value, label, emoji}. Left said in the FIRST line,
    right in the LAST line. Labels at most 12 characters. The smaller number goes on the LEFT
    (a short right bar sits under YouTube's buttons); for a small part of a big total, use `l_split`.
  - `l_cards`: header + exactly 2 cards {emoji, label}; lines = 3 (header, card 1, card 2); add "tail": 0.8.
  - `l_flip`: emoji, stamp (said in line 1), pill and card (said in line 2).
  - `l_stats`: count {value, label} said in line 1, ring {value, label} said in line 2 (ring value is a %).
  - `l_split`: part {label, value} said in line 1, whole {label, value} said in line 2, optional verdict said in
    the last line.
- RULE 23: every on-screen text (tag, pill, stamp, header, labels, values, card, answer, verdict) must be SAID in
  its own scene's lines. Numbers are matched by their digits ("$5.9B" needs "$5.9 billion" said), words by
  their content words. On-screen texts are short: labels and stamps 18 characters or fewer, values 7 or fewer.
- Money: write "$5.9 billion", "$412 million", "92%" in lines (the voice says them naturally). No "~", no "&",
  no "x" for times, no B or M abbreviations in lines (only on screen), no other currency signs.
- "hi": 2-3 words from that scene's lines to highlight in the captions.
- Emoji: common ones only (one per field).
