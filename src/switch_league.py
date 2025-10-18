#!/usr/bin/env python3
import argparse, sys, subprocess
from pathlib import Path
from yahoo_common import load_tokens, get_json, save_json, API_BASE, DATA_DIR

PURGE_FILES = [
    "settings.json", "standings.json", "teams.json", "draftresults.json",
    "ready_for_pick.json", "context_for_draft.json", "free_agents_ALL.json"
]

def purge():
    for name in PURGE_FILES:
        p = DATA_DIR / name
        if p.exists():
            p.unlink()
    for p in DATA_DIR.glob("free_agents_*.json"):
        p.unlink()
    print("Purged league-specific cache files in data/")

def fetch_all(league_key: str, access: str):
    for ep in ("settings", "standings", "teams", "draftresults"):
        url = f"{API_BASE}/league/{league_key}/{ep}?format=json"
        data = get_json(url, access)
        save_json(data, DATA_DIR / f"{ep}.json")
        print(f"Refreshed data/{ep}.json (league_key={league_key})")

def maybe_refresh_players(league_key: str, access: str):
    try:
        # reuse helper from build_context.py
        from build_context import _fetch_players_cache
        _fetch_players_cache(access, league_key)
        print(f"Refreshed data/free_agents_ALL.json (league_key={league_key})")
    except Exception as e:
        print(f"Skipping players cache refresh: {e}")

def maybe_build_context(league_key: str, refresh_players: bool, recommend: bool, emit_prompts: bool):
    # We already saved fresh JSONs; run build_context without extra live fetches
    cmd = [sys.executable, "src/build_context.py", "--league-key", league_key]
    if refresh_players:
        cmd.append("--refresh-players")
    if recommend:
        cmd.append("--recommend")
    if emit_prompts:
        cmd.append("--emit-prompts")
    print("Running:", " ".join(cmd))
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError:
        # Fallback if your build_context.py doesn't yet support --league-key
        print("Warning: build_context.py failed (maybe missing --league-key). Retrying without it.")
        cmd = [sys.executable, "src/build_context.py"]
        if refresh_players:
            cmd.append("--refresh-players")
        if recommend:
            cmd.append("--recommend")
        if emit_prompts:
            cmd.append("--emit-prompts")
        subprocess.run(cmd, check=True)

def main():
    ap = argparse.ArgumentParser(description="Switch active Yahoo league: purge cache and refetch core files.")
    ap.add_argument("--league-key", required=True, help="e.g. 461.l.386172")
    ap.add_argument("--no-purge", action="store_true", help="Do not delete cached files before fetching")
    ap.add_argument("--refresh-players", action="store_true", help="Also refresh the ALL players cache")
    ap.add_argument("--build-context", action="store_true", help="Run build_context.py after fetching")
    ap.add_argument("--recommend", action="store_true", help="Include recommendation summaries when building context")
    ap.add_argument("--emit-prompts", action="store_true", help="Emit prompt files when building context")
    args = ap.parse_args()

    access = load_tokens()["access_token"]

    if not args.no_purge:
        purge()

    fetch_all(args.league_key, access)

    if args.refresh_players:
        maybe_refresh_players(args.league_key, access)

    if args.build_context:
        maybe_build_context(args.league_key, args.refresh_players, args.recommend, args.emit_prompts)

if __name__ == "__main__":
    main()