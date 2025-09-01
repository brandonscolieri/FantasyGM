import json, requests
from pathlib import Path
from dotenv import dotenv_values

API_BASE = "https://fantasysports.yahooapis.com/fantasy/v2"

root = Path(__file__).resolve().parents[1]
cfg = dotenv_values(str(root / "fantasy_football.env"))
LEAGUE_ID = str(cfg["LEAGUE_ID"])  # numeric id from your env
TOKENS_FILE = root / "yahoo_tokens.json"
DATA_DIR = root / "data"
DATA_DIR.mkdir(exist_ok=True)

def auth_headers(access_token: str):
    return {"Authorization": f"Bearer {access_token}"}

def load_tokens():
    with open(TOKENS_FILE) as f:
        return json.load(f)

def get_user_games(access_token: str):
    url = f"{API_BASE}/users;use_login=1/games?format=json"
    r = requests.get(url, headers=auth_headers(access_token))
    r.raise_for_status()
    return r.json()

def get_user_leagues_for_game(access_token: str, game_key: str):
    url = f"{API_BASE}/users;use_login=1/games;game_keys={game_key}/leagues?format=json"
    r = requests.get(url, headers=auth_headers(access_token))
    r.raise_for_status()
    return r.json()

def find_league_key(access_token: str, target_league_id: str) -> str:
    games = get_user_games(access_token)
    gnodes = games["fantasy_content"]["users"]["0"]["user"][1]["games"]
    count = int(gnodes["count"])
    for i in range(count):
        game_key = gnodes[str(i)]["game"][0]["game_key"]
        leagues_json = get_user_leagues_for_game(access_token, game_key)
        lnodes = leagues_json["fantasy_content"]["users"]["0"]["user"][1]["games"]["0"]["game"][1]["leagues"]
        lcount = int(lnodes["count"])
        for j in range(lcount):
            league = lnodes[str(j)]["league"]
            league_id = str(league[0]["league_id"])
            if league_id == target_league_id:
                return league[0]["league_key"]
    raise RuntimeError(f"League id {target_league_id} not found for this user.")

def get_league_standings(access_token: str, league_key: str):
    url = f"{API_BASE}/league/{league_key}/standings?format=json"
    r = requests.get(url, headers=auth_headers(access_token))
    r.raise_for_status()
    return r.json()

if __name__ == "__main__":
    tokens = load_tokens()
    access_token = tokens["access_token"]

    league_key = find_league_key(access_token, LEAGUE_ID)
    print("Resolved league_key:", league_key)

    standings_raw = get_league_standings(access_token, league_key)

    # Optional: save pretty for inspection / feeding to OpenAI later
    out = DATA_DIR / "standings.json"
    with open(out, "w") as f:
        json.dump(standings_raw, f, indent=2)
    print(f"Standings JSON saved to {out}")
