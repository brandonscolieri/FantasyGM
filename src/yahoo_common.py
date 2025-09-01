import json, requests
from pathlib import Path
from dotenv import dotenv_values

API_BASE = "https://fantasysports.yahooapis.com/fantasy/v2"
ROOT = Path(__file__).resolve().parents[1]
CFG = dotenv_values(str(ROOT / "fantasy_football.env"))
TOKENS_FILE = ROOT / "yahoo_tokens.json"
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

def load_tokens():
    with open(TOKENS_FILE) as f:
        return json.load(f)

def headers(access_token: str):
    return {"Authorization": f"Bearer {access_token}"}

def get_json(url: str, access_token: str):
    r = requests.get(url, headers=headers(access_token))
    r.raise_for_status()
    return r.json()

def save_json(payload, path: Path):
    with open(path, "w") as f:
        json.dump(payload, f, indent=2)

def resolve_league_key_from_standings():
    # Prefer the league_key already saved by pull_league.py
    standings_path = DATA_DIR / "standings.json"
    if standings_path.exists():
        d = json.loads(standings_path.read_text())
        return d["fantasy_content"]["league"][0]["league_key"]
    # Fallback: derive from env (LEAGUE_ID + a game_key you already know)
    # but standings.json should exist by now.
    raise RuntimeError("Could not resolve league_key (expected data/standings.json).")
