from pathlib import Path
from yahoo_common import load_tokens, get_json, save_json, resolve_league_key_from_standings, DATA_DIR, API_BASE

if __name__ == "__main__":
    tokens = load_tokens()
    access = tokens["access_token"]
    league_key = resolve_league_key_from_standings()

    url = f"{API_BASE}/league/{league_key}/settings?format=json"
    data = get_json(url, access)
    save_json(data, DATA_DIR / "settings.json")
    print("Wrote data/settings.json")
