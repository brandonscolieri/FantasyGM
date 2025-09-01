import argparse
from typing import Optional
from yahoo_common import load_tokens, get_json, save_json, resolve_league_key_from_standings, DATA_DIR, API_BASE

# Yahoo's players collections are paged. We iterate "start" until we hit the limit or no more items.
def fetch_free_agents(access_token: str, league_key: str, position: Optional[str], sort: str, max_players: int):
    results = []
    start = 0
    page = 0
    # Yahoo typically returns up to 25 per page by default.
    while len(results) < max_players:
        parts = [f"{API_BASE}/league/{league_key}/players;status=A"]
        if position:
            parts[-1] += f";position={position}"
        parts[-1] += f";start={start}"
        # sort by O-Rank (Yahoo's pre-season rank) or "PTS" etc. if you prefer.
        if sort:
            parts[-1] += f";sort={sort}"
        url = parts[0] + "?format=json"
        data = get_json(url, access_token)

        # Dive to where players live (if present)
        try:
            players = (data["fantasy_content"]["league"][1]["players"])
            count = int(players["count"])
        except Exception:
            count = 0

        if count == 0:
            break

        # Collect the page's raw blob
        results.append(data)
        page += 1
        start += count

    return results

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--position", default="", help="QB,RB,WR,TE,K,DEF or empty for all")
    ap.add_argument("--sort", default="OR", help="Sort key (e.g., OR for O-Rank)")
    ap.add_argument("--limit", type=int, default=200, help="Approx max players to fetch")
    args = ap.parse_args()

    tokens = load_tokens()
    access = tokens["access_token"]
    league_key = resolve_league_key_from_standings()

    blobs = fetch_free_agents(access, league_key,
                              position=(args.position or None),
                              sort=args.sort,
                              max_players=args.limit)

    # Save one file per position (or generic if none)
    pos_tag = (args.position or "ALL").upper()
    out = DATA_DIR / f"free_agents_{pos_tag}.json"
    save_json({"pages": len(blobs), "payload": blobs}, out)
    print(f"Wrote {out}")
