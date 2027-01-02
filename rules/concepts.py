"""Channel factory copy (universal rule). Put beside dupes.py, scripts/ and uploads/. Concept-level duplicate check, plain code, no model calls (owner 2027-01-02: "you're not posting duplicate
concepts again and again"; "Any channel, you have to check all the existing videos"; "When you start the
multi-agent debate, you already know what is duplicating"; "All this should be embedded in code logic").

A title check (ledger/dupes.py) misses a repeat told in new words, like "Why Rolex Makes Fewer Watches" and "Why
You Can't Just Buy a Birkin": both are the scarcity idea. So every script and every video gets concept keys:
  company    - the brand it is about (first company hashtag or tag), or "" for an idea with no brand;
  mechanism  - the business idea, from a fixed list of phrases (MECHANISMS), or a script's own "concept" field;
  words      - the meaningful words of its title, tags and description.
Two items are the same concept when any of these holds:
  1. they share a mechanism (the idea was told once; a new brand doesn't make it new);
  2. same company and their words overlap at WORDS_SAME_COMPANY or more;
  3. their words overlap at WORDS_ANY or more, or their titles are the same topic (dupes.same_topic).
It runs first: before the free review loop spends a round, before the queue renders, and the list of taken
concepts goes into the reviewers' prompt so they reject repeats too.

Taken = every queued script, every upload record, and every video on the channel: uploads/_channel_videos.json
(the full list each upload run saves from the YouTube API) plus the channel's public feed when it can be read."""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("CHANNEL_DATA_DIR") or Path(__file__).resolve().parent)
sys.path.insert(0, str(ROOT))
import dupes  # noqa: E402

CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "")   # set to the channel's ID (UC...) in its workflow env
WORDS_ANY = 0.40
WORDS_SAME_COMPANY = 0.25

# canonical idea -> phrases that name it (lower case, matched on word boundaries)
MECHANISMS: dict[str, list[str]] = {
    "loss_leader": ["loss leader", "sells at a loss", "sold at a loss", "lose money on", "hot dog", "rotisserie",
                    "still $1.50", "$4.99 chicken"],
    "membership_model": ["membership fee", "membership fees", "member fee", "renewal rate"],
    "cheap_gym_model": ["planet fitness", "gym so cheap", "gym members never", "members who never show"],
    "store_layout_maze": ["maze", "store layout", "one-way path", "built like a"],
    "few_products": ["few products", "fewer products", "so few items", "4,000 items", "4,000 skus", "sku", "skus"],
    "charm_pricing": ["end in 9", "ends in 9", "ending in 9", "end in .99", "charm pric", "left digit", "$49"],
    "cart_deposit": ["quarter for a cart", "cart quarter", "quarter in the cart", "coin lock", "cart deposit", "quarter to unlock"],
    "overbooking": ["overbook", "overbooking", "oversell seats", "no-show"],
    "gas_station_store": ["gas station", "fuel margin", "pennies on gas", "convenience store"],
    "landlord_real_estate": ["landlord", "real estate", "owns the land", "rent from"],
    "float_stored_value": ["float", "stored value", "gift card", "preloaded", "holds your money",
                           "holds $", "paid to hold"],
    "scarcity": ["scarcity", "fewer watches", "waitlist", "waiting list", "can't just buy", "limited on purpose",
                 "makes fewer", "build fewer", "limits production"],
    "razor_blade": ["printer ink", "ink costs", "razor and blade", "razor-and-blade", "cartridge"],
    "concession_markup": ["popcorn", "concession"],
    "payment_network": ["visa", "mastercard", "payment network", "never lends"],
    "default_search_deal": ["paid apple", "default search", "search deal"],
    "co_brand_card": ["amex paid delta", "co-brand", "cobrand", "miles to amex"],
    "licensing_royalty": ["royalt", "licens", "barely makes chips"],
    "no_franchise": ["never franchise", "won't franchise", "no franchise", "company-owned"],
    "closed_sundays": ["closed sunday", "closed on sunday"],
    "asset_light": ["asset-light", "asset light", "doesn't own the hotels", "owns no hotels"],
    "cash_cycle": ["cash conversion", "negative working capital", "pays suppliers", "paying later", "unpaid bills"],
    "bottler_system": ["bottler", "syrup"],
    "ancillary_fees": ["bag fee", "seat fee", "ancillary", "fees for everything", "paid extras", "not fares"],
    "regulatory_credits": ["regulatory credit", "emission credit", "carbon credit", "zero-emission credit"],
    "revenue_sharing": ["revenue sharing", "revenue-sharing", "salary cap"],
    "media_marketing_company": ["media company", "red bull"],
    "cloud_profit": ["aws", "cloud profit"],
    "snack_side_business": ["frito", "snacks make more"],
    "bank_savings_spread": ["savings account", "pays you 0", "bank keeps"],
    "private_label": ["private label", "store brand", "own brand"],
    "small_format_store": ["dollar general", "rural store", "small box"],
    "streaming_payouts": ["per stream", "spotify pays"],
    "tech_pizza": ["domino", "pizza tracker", "tech company that sells pizza"],
}
# a brand the mechanism names by itself doesn't count as the company for rule 2
COMPANY_SKIP = {"business", "shorts", "money", "finance", "economics", "retail", "psychology", "pricing"}


def _low(s) -> str:
    return " " + re.sub(r"\s+", " ", str(s or "").lower().replace("’", "'")) + " "


def mechanisms_in(text: str) -> set[str]:
    t = _low(text)
    out = set()
    for key, phrases in MECHANISMS.items():
        for p in phrases:
            pat = r"(?<![a-z0-9])" + re.escape(p) + (r"" if p.endswith(("pric", "royalt", "licens")) else r"(?:s|es)?(?![a-z])")
            if re.search(pat, t):
                out.add(key)
                break
    return out


def company_of(item: dict) -> str:
    """The brand: the first company tag (script tags or title hashtag), else ""."""
    for t in list(item.get("tags") or []) + re.findall(r"#(\w+)", str(item.get("title", ""))):
        k = re.sub(r"[^a-z0-9]", "", str(t).lower())
        if k and k not in COMPANY_SKIP and len(k) > 1:
            return k
    return ""


def keys(item: dict) -> dict:
    """item: a script dict or {title, description?, tags?}. Returns {company, mechanisms, words}."""
    desc = str(item.get("description", "")).split("Sources:")[0]
    text = " ".join([str(item.get("title", "")), " ".join(map(str, item.get("tags") or [])), desc])
    mech = mechanisms_in(text)
    declared = item.get("concept") or {}
    if isinstance(declared, dict) and declared.get("mechanism"):
        mech = {str(declared["mechanism"])}
    company = (str(declared.get("company", "")).lower() if isinstance(declared, dict) and declared.get("company")
               else company_of(item))
    return {"company": re.sub(r"[^a-z0-9]", "", company), "mechanisms": mech, "words": dupes.words(text)}


def overlap(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def same_concept(a: dict, b: dict) -> str:
    """Why two items are the same concept, or "" if they are not."""
    ka, kb = keys(a), keys(b)
    shared = ka["mechanisms"] & kb["mechanisms"]
    if shared:
        return f"same idea ({', '.join(sorted(shared))})"
    w = overlap(ka["words"], kb["words"])
    if ka["company"] and ka["company"] == kb["company"] and w >= WORDS_SAME_COMPANY:
        return f"same company ({ka['company']}) and {w:.0%} same words"
    if w >= WORDS_ANY:
        return f"{w:.0%} same words"
    if dupes.same_topic(a.get("title", ""), b.get("title", "")):
        return "same title topic"
    return ""


def feed_videos(channel_id: str = CHANNEL_ID, timeout: int = 20) -> list[dict]:
    """The channel's public feed (latest 15, with descriptions). Free, no key. [] when it can't be read."""
    if not channel_id:
        return []
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}",
                                    timeout=timeout) as r:
            xml = r.read().decode(errors="replace")
    except Exception:                                   # noqa: BLE001 - the saved list still covers every upload
        return []
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", e)
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        desc = re.search(r"<media:description>(.*?)</media:description>", e, re.S)
        if vid and title:
            out.append({"id": vid.group(1), "title": _unxml(title.group(1)),
                        "description": _unxml(desc.group(1)) if desc else ""})
    return out


def _unxml(s: str) -> str:
    return (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            .replace("&#39;", "'").strip())


def taken(exclude_stem: str = "", online: bool = True) -> list[dict]:
    """Everything already told: queued scripts, upload records and every channel video, each with its text.
    A video made from one of our scripts carries that script's tags and description."""
    scripts = {}
    for f in sorted((ROOT / "scripts").glob("*.json")):
        try:
            scripts[f.stem] = json.loads(f.read_text())
        except ValueError:
            continue
    stem_of = {}
    for f in (ROOT / "uploads").glob("*.json"):
        if not f.name.startswith("_"):
            stem_of[json.loads(f.read_text()).get("video_id")] = f.stem
    out, seen_ids = [], set()
    for stem, s in scripts.items():
        if stem == exclude_stem:
            continue
        where = "posted" if (ROOT / "uploads" / f"{stem}.json").exists() else "queued script"
        out.append({"where": where, "id": stem, "stem": stem, "title": s.get("title", ""),
                    "description": s.get("description", ""), "tags": s.get("tags", []),
                    "concept": s.get("concept")})
    for stem in stem_of.values():
        seen_ids.add(stem)
    vids = []
    if dupes.CHANNEL.exists():
        vids += json.loads(dupes.CHANNEL.read_text()).get("videos", [])
    if online:
        vids += feed_videos()
    cleaned = dupes.cleaned_ids()
    own = stem_of.get
    merged: dict[str, dict] = {}
    for v in vids:
        if not v.get("id") or v["id"] in cleaned:
            continue
        m = merged.setdefault(v["id"], {"id": v["id"], "title": "", "description": ""})
        m["title"] = v.get("title") or m["title"]
        m["description"] = v.get("description") or m["description"]
    for vid, v in merged.items():
        stem = own(vid, "")
        if stem == exclude_stem and stem:
            continue
        if stem and stem in scripts:                    # already listed with its script's full text
            continue
        out.append({"where": "on the channel", "id": vid, "stem": stem, "title": v["title"],
                    "description": v["description"]})
    return out


def duplicate(item: dict, others: list[dict], stem: str = "") -> dict | None:
    """The first taken item that tells the same concept, with a reason; None if the concept is new."""
    for o in others:
        if stem and o.get("stem") == stem:
            continue
        why = same_concept(item, o)
        if why:
            return {**o, "why": why}
    return None


def posted_duplicate(item: dict, exclude_stem: str = "", online: bool = True) -> dict | None:
    """Render and upload time: only posted and channel videos block; waiting scripts are ordered by the queue."""
    return duplicate(item, [t for t in taken(exclude_stem=exclude_stem, online=online)
                            if t["where"] != "queued script"], stem=exclude_stem)


def check_script(path: Path, online: bool = True) -> dict | None:
    s = json.loads(Path(path).read_text())
    return duplicate(s, taken(exclude_stem=Path(path).stem, online=online), stem=Path(path).stem)


def taken_list_for_prompt(exclude_stem: str = "", online: bool = True, limit: int = 80) -> str:
    """One line per told concept, for the reviewers and the topic picker: they reject repeats up front."""
    rows = []
    for o in taken(exclude_stem=exclude_stem, online=online)[:limit]:
        k = keys(o)
        rows.append(f"- {o['title'][:80]} [{o['where']}; idea: {', '.join(sorted(k['mechanisms'])) or 'other'}]")
    return "\n".join(rows)


if __name__ == "__main__":                              # python ledger/concepts.py [script.json ...]
    paths = [Path(p) for p in sys.argv[1:]]
    if paths:
        bad = 0
        for p in paths:
            hit = check_script(p)
            print(f"{p.stem}: " + (f"DUPLICATE of {hit['where']} {hit['id']} ({hit['title']}): {hit['why']}"
                                   if hit else "new concept"))
            bad += bool(hit)
        sys.exit(1 if bad else 0)
    rows = taken()
    n = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a.get("stem") and a["stem"] == b.get("stem"):
                continue
            why = same_concept(a, b)
            if why:
                n += 1
                print(f"{a['where']} {a['id']}: {a['title'][:50]}  <->  {b['where']} {b['id']}: {b['title'][:50]}  [{why}]")
    print(f"{len(rows)} items, {n} same-concept pairs")
