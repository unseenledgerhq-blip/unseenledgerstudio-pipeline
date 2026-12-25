"""One-time: give the pipeline access to a YouTube channel: upload + read stats + read retention.

  python -m pip install google-auth-oauthlib google-api-python-client
  python shorts/connect_channel.py --channel "Unseen Ledger"

A browser opens: sign in with the Google account that owns the channel and pick the channel itself (not
your personal profile). The script checks the signed-in channel by its YouTube channel id (UC...), which never
changes when the channel is renamed; the id comes from --channel-id, ledger/channel.json "channel_id", or the
"channel_id" the daily stats save in ledger/uploads/_stats.json (read from the repo with the GitHub CLI when this
folder has no copy). Only when no id is known yet does it fall back to the name, where the saved name may be the
start of the channel's current name ("Unseen Ledger" matches the renamed "Unseen Ledger Studio"). The key is
stored as the repo secret YT_TOKEN_<CHANNEL> with the GitHub CLI, so the key never lands in a file or a message.
<CHANNEL> is always the pipeline's own name from ledger/channel.json, so --channel "Unseen Ledger Studio" still
saves YT_TOKEN_UNSEEN_LEDGER, the secret the daily run reads.
The key includes yt-analytics.readonly, so the daily stats can read retention (average % watched).
--client: a Desktop OAuth client file from Google Cloud, or any token.json made earlier (its client id and
secret are reused). Left out, the script looks for client_secret*.json / client_secrets.json / token*.json
in this folder, blobby_pipeline\\, Downloads and your home folder (4 levels deep).
If the stats later say "YouTube Analytics API ... not been used / disabled", turn on "YouTube Analytics
API" once in the same Google Cloud project as the client file (APIs & Services > Library).
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/yt-analytics.readonly"]
DEFAULT_REPO = "unseenledgerhq-blip/unseenledgerstudio-pipeline"
CLIENT = re.compile(r"^client_secrets?.*\.json$", re.I)
TOKEN = re.compile(r"^token.*\.json$", re.I)
SKIP = {"node_modules", ".git", "AppData", "Library", ".cache", "venv", ".venv", "site-packages"}


def client_config(path: str):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if "installed" in d or "web" in d:
        return d
    if isinstance(d, dict) and d.get("client_id") and d.get("client_secret"):
        return {"installed": {"client_id": d["client_id"], "client_secret": d["client_secret"],
                              "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                              "token_uri": "https://oauth2.googleapis.com/token",
                              "redirect_uris": ["http://localhost"]}}
    return None


def find_client() -> str:
    """An OAuth client file first (client_secret*.json), a saved token*.json only if none exists."""
    home = Path.home()
    first = [Path.cwd(), Path.cwd() / "blobby_pipeline", home / "Downloads", home / "BlobbyWorld" / "blobby_pipeline",
             home / "BlobbyWorld", home / "Projects", home]
    for pat in (CLIENT, TOKEN):
        for d in first:
            for p in sorted(d.glob("*.json")) if d.is_dir() else []:
                if pat.match(p.name) and client_config(str(p)):
                    return str(p)
        for root, dirs, files in os.walk(home):
            depth = len(Path(root).relative_to(home).parts)
            dirs[:] = [] if depth >= 4 else [x for x in dirs if x not in SKIP and not x.startswith(".")]
            for f in sorted(files):
                if pat.match(f) and client_config(os.path.join(root, f)):
                    return os.path.join(root, f)
    raise SystemExit("No Google OAuth client file found. Pass --client <client_secret.json or a token.json>.")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def read_json(rel: str, repo: str) -> dict:
    """A repo file: the local checkout next to this script first, then the GitHub copy through the GitHub CLI."""
    local = Path(__file__).resolve().parent.parent / rel
    try:
        if local.exists():
            return json.loads(local.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/contents/{rel}", "-H", "Accept: application/vnd.github.raw"],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def pipeline_name(channel: str, policy: dict) -> str:
    """The name the pipeline keys its secret by (ledger/channel.json "channel"), when the given name is that name or
    the channel's newer, longer name; otherwise the given name unchanged (another channel)."""
    known = policy.get("channel", "")
    if known and norm(known) and norm(channel).startswith(norm(known)):
        return known
    return channel


def known_channel_id(arg: str, policy: dict, repo: str) -> str:
    for cid in (arg, policy.get("channel_id", ""), read_json("ledger/uploads/_stats.json", repo).get("channel_id", "")):
        if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", cid or ""):
            return cid
    return ""


def same_channel(got_id: str, got_title: str, want_id: str, want_name: str) -> bool:
    """By id when one is known (a rename changes nothing); otherwise the saved name must be the whole current name
    or its start ("Unseen Ledger" -> "Unseen Ledger Studio")."""
    if want_id:
        return got_id == want_id
    return bool(norm(want_name)) and norm(got_title).startswith(norm(want_name))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", required=True)
    ap.add_argument("--channel-id", default="", help="YouTube channel id (UC...), checked instead of the name")
    ap.add_argument("--client", default="")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    a = ap.parse_args()
    policy = read_json("ledger/channel.json", a.repo)
    channel = pipeline_name(a.channel, policy)
    want_id = known_channel_id(a.channel_id, policy, a.repo) if channel == policy.get("channel") else a.channel_id
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    path = a.client or find_client()
    cfg = client_config(path)
    if not cfg:
        raise SystemExit(f"{path} is neither an OAuth client file nor a token with client_id/client_secret")
    print(f"Using the Google client in {path}")
    creds = InstalledAppFlow.from_client_config(cfg, SCOPES).run_local_server(
        port=0, prompt="consent", access_type="offline")
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
    got = items[0]["snippet"]["title"] if items else ""
    got_id = items[0].get("id", "") if items else ""
    if not same_channel(got_id, got, want_id, channel):
        want = f"channel id {want_id}" if want_id else f"'{channel}'"
        raise SystemExit(f"Signed in as channel '{got}' ({got_id or 'no id'}), not {want}. "
                         f"Run again and pick the {channel} channel.")
    name = "YT_TOKEN_" + re.sub(r"[^A-Z0-9]", "_", channel.upper())
    subprocess.run(["gh", "secret", "set", name, "-R", a.repo], input=creds.to_json(), text=True, check=True)
    print(f"Saved {name} on {a.repo} for channel '{got}' ({got_id}) (upload, stats and retention).")
    try:   # check retention can be read right away
        ya = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        ya.reports().query(ids="channel==MINE", startDate="2026-01-01", endDate="2026-12-31", metrics="views").execute()
        print("Retention check: OK")
    except Exception as e:
        print(f"Retention check failed: {str(e)[:300]}\nTurn on 'YouTube Analytics API' in this client's Google Cloud project.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
