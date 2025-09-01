import json, requests
from dotenv import dotenv_values
from pathlib import Path

root = Path(__file__).resolve().parents[1]
cfg = dotenv_values(str(root / "fantasy_football.env"))

CLIENT_ID = cfg["CLIENT_ID_CONSUMER_KEY"]
CLIENT_SECRET = cfg["CLIENT_SECRET_CONSUMER_SECRET"]
TOKENS_FILE = root / "yahoo_tokens.json"

with open(TOKENS_FILE) as f:
    tokens = json.load(f)

refresh_token = tokens["refresh_token"]

r = requests.post(
    "https://api.login.yahoo.com/oauth2/get_token",
    data={"grant_type": "refresh_token", "refresh_token": refresh_token},
    auth=(CLIENT_ID, CLIENT_SECRET),
)
r.raise_for_status()
new_tokens = r.json()
with open(TOKENS_FILE, "w") as f:
    json.dump(new_tokens, f, indent=2)

print("Refreshed. New access token saved to yahoo_tokens.json.")
