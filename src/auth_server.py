import json, secrets, urllib.parse, requests
from flask import Flask, request, redirect
from dotenv import dotenv_values
from pathlib import Path

# Load from env file
cfg = dotenv_values(str(Path(__file__).resolve().parents[1] / "fantasy_football.env"))

CLIENT_ID = cfg["CLIENT_ID_CONSUMER_KEY"]
CLIENT_SECRET = cfg["CLIENT_SECRET_CONSUMER_SECRET"]
REDIRECT_URI = cfg["REDIRECT_URI"]               # e.g., https://localhost:8080/callback
SCOPE = cfg["SCOPE"]                               # Yahoo Fantasy read-only scope
STATE = secrets.token_urlsafe(16)
TOKENS_PATH = Path(__file__).resolve().parents[1] / "yahoo_tokens.json"

app = Flask(__name__)

@app.route("/")
def start():
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "state": STATE,
    }
    url = "https://api.login.yahoo.com/oauth2/request_auth?" + urllib.parse.urlencode(params)
    return redirect(url)

@app.route("/callback")
def callback():
    if request.args.get("state") != STATE:
        return "State mismatch", 400
    code = request.args["code"]

    token_url = "https://api.login.yahoo.com/oauth2/get_token"
    data = {
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
        "code": code,
    }
    r = requests.post(token_url, data=data, auth=(CLIENT_ID, CLIENT_SECRET))
    r.raise_for_status()
    tokens = r.json()
    with open(TOKENS_PATH, "w") as f:
        json.dump(tokens, f, indent=2)
    return "Auth complete. Tokens saved to yahoo_tokens.json. You can close this tab."

if __name__ == "__main__":
    # HTTPS using the certs we created
    root = Path(__file__).resolve().parents[1]
    cert = root / "certs" / "localhost.crt"
    key  = root / "certs" / "localhost.key"
    app.run(host="localhost", port=8080, ssl_context=(str(cert), str(key)))
