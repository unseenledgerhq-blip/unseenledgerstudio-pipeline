"""Free reviewers for every channel (channel factory, owner 2027-01-01/02: "always hunt for token saving
opportunities", "I hate seeing failed pipelines"). Plain HTTP, no Claude tokens:
  ask_a - GitHub Models (GH_MODELS_TOKEN in ALL_SECRETS or env, else GITHUB_TOKEN), then Gemini Pro models, then a
          Gemini flash model;
  Each reviewer keeps the model that answered first in a run (reviewer_models() names them): record them with
  any calibrated bar and read the bar again when they differ.
  ask_b - Gemini flash (GEMINI_API_KEYS rotated, pasted Windows keys cleaned; today's model names read from the
          API; a retired model follows the replacement its 404 names), then a second GitHub model.
A channel's review loop calls ask_a/ask_b with its own prompts and storyboard, and wraps its main in
pipeline_guard.never_red so a quota or an outage is a saved skip, never a red run."""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

FALLBACK_A = GEMINI_FIXED_A = ("gemini-3.8-pro", "gemini-2.5-pro")   # used only if the model list can't be read
_A_USED = ["openai/gpt-4.1"]
_B_USED = [""]
_STICK: dict = {}    # each reviewer keeps the model it first answered from in a run, so a video and the bar it is
                     # held to are read by the same two models (Jan 2: reviewer A moved between models across runs)

# ---------- model calls (free tiers) ----------

def _post(url: str, body: dict, headers: dict, tries: int = 4) -> dict:
    data = json.dumps(body).encode()
    for i in range(tries):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                raw = r.read().decode(errors="replace")
                status = r.status
            try:
                return json.loads(raw)
            except ValueError:                           # an empty or non-JSON 2xx body: retry, then say what came back
                if i < tries - 1:
                    time.sleep(15 * (i + 1))
                    continue
                raise RuntimeError(f"{url.split('/')[2]} HTTP {status} sent no JSON: {raw[:200]!r}")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(20 * (i + 1))
                continue
            raise RuntimeError(f"{url.split('/')[2]} HTTP {e.code}: {e.read().decode()[:300]}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:   # timeouts, dropped links
            if i < tries - 1:
                time.sleep(15 * (i + 1))
                continue
            raise RuntimeError(f"{url.split('/')[2]} {type(e).__name__}: {e}") from e
    raise RuntimeError("unreachable")


def _get(url: str, headers: dict) -> dict:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


GEMINI_FIXED = ("gemini-3.8-flash", "gemini-3.8-pro", "gemini-2.5-flash", "gemini-2.5-pro")
_MODELS: dict = {}


def _version(name: str) -> tuple:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return (float(m.group(1)) if m else 0.0, "preview" not in name and "exp" not in name)


def pick_gemini(listing: dict) -> tuple[str, list[str]]:
    """From the API's model list: reviewer B = newest stable flash; reviewer A's fallbacks = pros, newest first
    (stable before preview), then another flash. Lite, speech, image, audio and embedding models are left out."""
    names = [m["name"].split("/")[-1] for m in listing.get("models", [])
             if "generateContent" in (m.get("supportedGenerationMethods") or [])]
    names = [n for n in names if n.startswith("gemini-")
             and not re.search(r"lite|tts|image|audio|live|embed|vision|learnlm|nano", n)]
    rank = lambda n: (_version(n)[1], _version(n)[0])          # noqa: E731 - stable first, then newest
    flash = sorted((n for n in names if "flash" in n), key=rank, reverse=True)
    pro = sorted((n for n in names if "pro" in n), key=rank, reverse=True)
    if not flash and not pro:
        raise ValueError("no usable Gemini model listed")
    b = flash[0] if flash else pro[-1]
    a = [n for n in pro + flash[1:] if n != b]
    return b, a


def gemini_models() -> tuple[str, list[str]]:
    """Reviewer B's model and reviewer A's fallbacks, read once per run from the API (names change over time)."""
    if not _MODELS:
        try:
            key = (gemini_keys() or [""])[0]
            listing = _get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                           {"x-goog-api-key": key})
            _MODELS["listed"] = [m["name"].split("/")[-1] for m in listing.get("models", [])][:60]
            _MODELS["pick"] = pick_gemini(listing)
        except Exception:                                 # noqa: BLE001 - fixed names, and 404 replacements below
            _MODELS["pick"] = (GEMINI_FIXED[0], list(GEMINI_FIXED[1:]))
    b, a = _MODELS["pick"]
    b = os.environ.get("FREE_MODEL_B") or b
    return b, [m for m in a if m != b]


def model_info() -> dict:
    b, a = gemini_models()
    return {"a_first": os.environ.get("FREE_MODEL_A", "openai/gpt-4.1"), "a_fallbacks": a, "b": b,
            "listed": _MODELS.get("listed", [])}


def short_error(msg) -> str:
    """A long API error in a few words, so the run log shows every model's reason."""
    t = str(msg)
    code = re.search(r"HTTP (\d{3})", t)
    lim = re.search(r"metric: ([\w/.\-]+), limit: (\d+)", t)
    if lim:
        return f"HTTP {code.group(1) if code else '?'} free-tier limit {lim.group(2)} ({lim.group(1).split('/')[-1]})"
    m = re.search(r'"message": "([^"]{0,120})', t)
    return (f"HTTP {code.group(1)} " if code else "") + (m.group(1) if m else t[:120])


def replacement_model(msg: str) -> str:
    """A retired model's 404 names the one to use instead ("...use models/gemini-3.8-flash ...")."""
    m = re.search(r"use (?:models/)?(gemini-[a-z0-9.\-]+)", str(msg))
    return m.group(1).rstrip(".") if m else ""


def parse_json(text: str) -> dict:
    """The first JSON object in a model's reply (they sometimes wrap it in ``` fences or prose)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError(f"no JSON in reply: {text[:200]!r}")
    return json.loads(m.group(0))


def clean_secret(v: str) -> str:
    """A key pasted from a Windows .env file: drop a byte-order mark, quotes, spaces, CR and a NAME= prefix."""
    v = str(v or "").replace("\ufeff", "").strip().strip("[]").strip().strip('"').strip("'").strip()
    return v.split("=", 1)[1].strip().strip('"').strip("'") if re.match(r"^[A-Z_]+=", v) else v


def models_token() -> str:
    """GH_MODELS_TOKEN (a PAT with models access, in ALL_SECRETS or env) first; else the run's GITHUB_TOKEN."""
    try:
        allsec = json.loads(os.environ.get("ALL_SECRETS") or "{}")
    except ValueError:
        allsec = {}
    return clean_secret(allsec.get("GH_MODELS_TOKEN") or os.environ.get("GH_MODELS_TOKEN")
                        or os.environ.get("GITHUB_TOKEN", ""))


def reviewer_a_used() -> str:
    return _A_USED[0]


def reviewer_b_used() -> str:
    return _B_USED[0] or gemini_models()[0]


def reviewer_models() -> dict:
    return {"a": reviewer_a_used(), "b": reviewer_b_used()}


def _sticky(who: str, prompt: str, image):
    """This run's model for reviewer `who`, if one has answered; None when there is none or it now fails."""
    m = _STICK.get(who)
    if not m:
        return None
    try:
        return github_model(prompt, image, m) if m.startswith("openai/") else gemini(prompt, image, m)
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError):
        return None


def ask_a(prompt: str, image: bytes | None = None) -> dict:
    """GitHub Models first; if it is down or sends no JSON, a Gemini model other than reviewer B's."""
    content: list = [{"type": "text", "text": prompt}]
    if image:
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}})
    out = _sticky("a", prompt, image)
    if out is not None:
        _A_USED[0] = _STICK["a"]
        return out
    model = os.environ.get("FREE_MODEL_A", "openai/gpt-4.1")
    try:
        r = _post("https://models.github.ai/inference/chat/completions",
                  {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0.2},
                  {"Authorization": f"Bearer {models_token()}", "Accept": "application/json"}, tries=2)
        out = parse_json(r["choices"][0]["message"]["content"])
        _A_USED[0] = _STICK["a"] = model
        return out
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
        last: Exception = e
    errors = [f"GitHub Models: {short_error(last)}"]
    b_model, a_models = gemini_models()
    # pros first; free-tier pros can be at 0 quota, so end on a free flash (B's model, with A's own prompt)
    for fb in list(dict.fromkeys(a_models[:3] + [m for m in a_models if "flash" in m][:1] + [b_model])):
        try:
            out = gemini(prompt, image, fb)
            _A_USED[0] = fb
            _STICK.setdefault("a", fb)
            return out
        except (RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
            errors.append(f"{fb}: {short_error(e)}")
    raise RuntimeError("reviewer A unavailable: " + " | ".join(errors))


def gemini_keys() -> list[str]:
    """GEMINI_API_KEYS (comma, space or newline separated) first, then GEMINI_API_KEY; duplicates dropped."""
    raw = re.split(r"[\s,;]+", os.environ.get("GEMINI_API_KEYS", "")) + [os.environ.get("GEMINI_API_KEY", "")]
    out: list[str] = []
    for k in (clean_secret(x) for x in raw):
        if k and k not in out:
            out.append(k)
    return out


FALLBACK_B_GITHUB = "openai/gpt-4o"   # reviewer B when every Gemini key is over quota (a model other than A's)


def github_model(prompt: str, image: bytes | None, model: str) -> dict:
    content: list = [{"type": "text", "text": prompt}]
    if image:
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image).decode()}})
    r = _post("https://models.github.ai/inference/chat/completions",
              {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0.2},
              {"Authorization": f"Bearer {models_token()}", "Accept": "application/json"}, tries=2)
    return parse_json(r["choices"][0]["message"]["content"])


def ask_b(prompt: str, image: bytes | None = None) -> dict:
    """Gemini flash first; if every key is over quota, a second GitHub model (not reviewer A's)."""
    b_model, a_models = gemini_models()
    flashes = [m for m in a_models if "flash" in m]
    a_flash = flashes[0] if flashes else ""                 # reviewer A's usual fallback: leave it to A if we can
    chain = [b_model] + [m for m in flashes if m != a_flash] + ([a_flash] if a_flash else [])
    out = _sticky("b", prompt, image)
    if out is not None:
        _B_USED[0] = _STICK["b"]
        return out
    first = ""
    for m in chain[:4]:                                     # a busy model (HTTP 503) passes to another flash model
        try:
            out = gemini(prompt, image, m)
            _B_USED[0] = m
            _STICK.setdefault("b", m)
            return out
        except (RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
            first = first or short_error(e)
    try:
        out = github_model(prompt, image, FALLBACK_B_GITHUB)
        _B_USED[0] = FALLBACK_B_GITHUB
        _STICK.setdefault("b", FALLBACK_B_GITHUB)
        return out
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"reviewer B unavailable: Gemini: {first} | {FALLBACK_B_GITHUB}: {short_error(e)}")


def gemini(prompt: str, image: bytes | None, model: str, _retry_depth: int = 0) -> dict:
    parts: list = [{"text": prompt}]
    if image:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}})
    keys = gemini_keys()
    if not keys:
        raise RuntimeError("no Gemini key: set GEMINI_API_KEY or GEMINI_API_KEYS")
    last: Exception | None = None
    for key in keys:                                   # a key at its free daily limit passes to the next one
        try:
            r = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      {"contents": [{"parts": parts}],
                       "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
                      {"x-goog-api-key": key}, tries=2)
            return parse_json(r["candidates"][0]["content"]["parts"][0]["text"])
        except RuntimeError as e:
            last = e
            new = replacement_model(e) if "HTTP 404" in str(e) else ""
            if new and new != model and not _retry_depth:   # a retired model: use the one the API names
                return gemini(prompt, image, new, _retry_depth=1)
            if "HTTP 429" not in str(e) and "HTTP 403" not in str(e):
                raise
    raise RuntimeError(f"every Gemini key is at its limit: {last}")


