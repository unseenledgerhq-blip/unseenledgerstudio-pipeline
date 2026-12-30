"""Voice check: natural pace with real pauses (owner Dec 30, 2026: "The voice in the videos is either too fast or
sounding unnatural ... more natural with pauses, punctuations. Not too slow, not too fast, the right balance.").
Free (numpy), no AI. Shared by every channel (rules/voice.py, from the channel factory).

  check(audio, sr, words, sentences) -> {"wps", "pauses", "problems"}

wps     words per second over the spoken stretch (first word to last), pauses included: natural is WPS
pauses  silences of at least PAUSE_S inside the narration: a person breathes between sentences, so there must be
        about one per sentence break"""
from __future__ import annotations

import numpy as np

WPS = (2.2, 2.85)          # about 130-170 words a minute with breaths: natural for an explainer narrator
PAUSE_S = 0.25
FRAME_S = 0.02


def check(audio: np.ndarray, sr: int, words: int, sentences: int) -> dict:
    n = int(sr * FRAME_S)
    k = len(audio) // n
    if not k or not words:
        return {"wps": 0.0, "pauses": 0, "problems": ["no narration"]}
    env = np.sqrt((audio[:k * n].reshape(k, n) ** 2).mean(axis=1))
    on = env > max(0.01, env.max() * 0.04)
    idx = np.nonzero(on)[0]
    first, last = idx[0], idx[-1]
    span = (last - first + 1) * FRAME_S
    pauses, run = 0, 0
    for v in on[first:last + 1]:
        if v:
            if run * FRAME_S >= PAUSE_S:
                pauses += 1
            run = 0
        else:
            run += 1
    wps = round(words / span, 2)
    probs = []
    if wps > WPS[1]:
        probs.append(f"voice too fast: {wps} words a second (natural {WPS[0]}-{WPS[1]}); trim words, never speed up")
    if wps < WPS[0]:
        probs.append(f"voice too slow: {wps} words a second (natural {WPS[0]}-{WPS[1]})")
    need = max(1, int(0.7 * (sentences - 1)))
    if pauses < need:
        probs.append(f"too few pauses: {pauses} breaths for {sentences} sentences (want at least {need})")
    return {"wps": wps, "pauses": pauses, "span_s": round(span, 2), "problems": probs}
