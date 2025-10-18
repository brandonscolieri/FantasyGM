import json, glob, argparse
from pathlib import Path
from collections import defaultdict

from yahoo_common import (
    load_tokens,
    get_json,
    save_json,
    resolve_league_key_from_standings,
    DATA_DIR,
    API_BASE,
)

# ----------------- helpers -----------------

def _read(path: Path):
    return json.loads(path.read_text()) if path.exists() else None

def _safe(d, path, default=None):
    cur = d
    for p in path:
        if isinstance(cur, list) and isinstance(p, int):
            if p >= len(cur):
                return default
            cur = cur[p]
        elif isinstance(cur, dict):
            if p not in cur:
                return default
            cur = cur[p]
        else:
            return default
    return cur

def _iter_players_from_page(page_json):
    """Yield (player_key, player_dict) for each player in a Yahoo page JSON."""
    try:
        players_node = page_json["fantasy_content"]["league"][1]["players"]
        count = int(players_node["count"])
    except Exception:
        return

    for i in range(count):
        try:
            p = players_node[str(i)]["player"]
            hdr = p[0]  # list of dicts
            player_key = None
            name = None
            team_abbr = None
            display_pos = None
            eligible_positions = []
            for obj in hdr:
                if not isinstance(obj, dict):
                    continue
                if "player_key" in obj:
                    player_key = obj["player_key"]
                if "name" in obj and isinstance(obj["name"], dict):
                    name = obj["name"].get("full")
                if "editorial_team_abbr" in obj:
                    team_abbr = obj["editorial_team_abbr"]
                if "display_position" in obj:
                    display_pos = obj["display_position"]
                if "eligible_positions" in obj:
                    for ep in obj["eligible_positions"]:
                        pos = ep.get("position")
                        if pos:
                            eligible_positions.append(pos)
            if player_key and name:
                yield player_key, {
                    "player_key": player_key,
                    "name": name,
                    "team": team_abbr,
                    "display_position": display_pos,
                    "eligible_positions": eligible_positions or None,
                }
        except Exception:
            continue

def _flatten_player_cache(cache_json):
    """Return (ordered_list, index_by_key) from a players cache."""
    ordered = []
    index = {}

    if cache_json is None:
        return ordered, index

    pages = cache_json.get("payload") if isinstance(cache_json, dict) else None
    if not pages:
        pages = [cache_json]

    rank = 1
    for page in pages:
        for key, p in _iter_players_from_page(page):
            if key in index:
                continue
            p["rank_index"] = rank
            ordered.append(p)
            index[key] = p
            rank += 1
    return ordered, index

def _fetch_players_cache(access_token: str, league_key: str, max_total: int = 1000):
    """Fetch a comprehensive players pool in OR order (ALL if possible; fallback to A) and save to free_agents_ALL.json."""
    def _fetch_with_clause(clause: str):
        results = []
        start = 0
        while True:
            url = f"{API_BASE}/league/{league_key}/players{clause};sort=OR;start={start}?format=json"
            page = get_json(url, access_token)
            try:
                count = int(page["fantasy_content"]["league"][1]["players"]["count"])
            except Exception:
                count = 0
            if count == 0:
                break
            results.append(page)
            start += count
            if start >= max_total:
                break
        return results

    # Try no status (ALL), then explicit ALL, then fallback to free agents only (A)
    attempts = ["", ";status=ALL", ";status=A"]
    results = []
    for clause in attempts:
        results = _fetch_with_clause(clause)
        if results:
            break

    cache = {"league_key": league_key, "pages": len(results), "payload": results}
    save_json(cache, DATA_DIR / "free_agents_ALL.json")
    return cache

def _compute_my_team_key(teams_json):
    try:
        tnodes = teams_json["fantasy_content"]["league"][1]["teams"]
        tcount = int(tnodes["count"])
        for i in range(tcount):
            t = tnodes[str(i)]["team"][0]
            team_key = None
            owned_by_current = 0
            for obj in t:
                if not isinstance(obj, dict):
                    continue
                if "team_key" in obj:
                    team_key = obj["team_key"]
                if "is_owned_by_current_login" in obj:
                    owned_by_current = obj["is_owned_by_current_login"]
            if str(owned_by_current) in ("1", 1):
                return team_key
    except Exception:
        pass
    return None

def _extract_drafted_set(draft_json):
    drafted = set()
    picks = []
    try:
        dr = draft_json["fantasy_content"]["league"][1]["draft_results"]
        count = int(dr["count"])
        for i in range(count):
            d = dr[str(i)]["draft_result"]
            pk = d.get("player_key")
            if pk:
                drafted.add(pk)
            picks.append(d)
    except Exception:
        pass
    return drafted, picks

def _summarize_my_needs(settings_json, my_picks, players_index):
    """Return a simple needs dict for starting slots (QB,RB,WR,TE,K,DEF), ignoring FLEX."""
    base_needs = defaultdict(int)
    try:
        rps = settings_json["fantasy_content"]["league"][1]["settings"][0]["roster_positions"]
        for item in rps:
            rp = item.get("roster_position", {})
            pos = rp.get("position")
            cnt = int(rp.get("count", 0))
            if rp.get("is_starting_position") == 1 and pos in {"QB","RB","WR","TE","K","DEF"}:
                base_needs[pos] += cnt
        have = defaultdict(int)
        for d in my_picks:
            pkey = d.get("player_key")
            meta = players_index.get(pkey)
            if not meta:
                continue
            pos_list = meta.get("eligible_positions") or []
            primary = None
            if pos_list:
                for pos in pos_list:
                    if pos in {"QB","RB","WR","TE","K","DEF"}:
                        primary = pos
                        break
            if not primary:
                dp = meta.get("display_position")
                if dp and dp in {"QB","RB","WR","TE","K","DEF"}:
                    primary = dp
            if primary:
                have[primary] += 1
        needs = {}
        for pos, req in base_needs.items():
            needs[pos] = max(0, req - have.get(pos, 0))
        return needs
    except Exception:
        return {}

def _top_remaining(ordered_players, drafted_set, limit=50, by_pos_limit=20):
    remaining = [p for p in ordered_players if p["player_key"] not in drafted_set]
    overall = remaining[:limit]
    by_pos = {}
    for pos in ("RB","WR","QB","TE","DEF","K"):
        by_pos[pos] = [p for p in remaining if (pos in (p.get("eligible_positions") or []) or p.get("display_position") == pos)][:by_pos_limit]
    return overall, by_pos

def _recommendations(ordered_players, drafted_set, needs, *, recommend_top=12, need_weight=0.7, scarcity_weight=0.3, devalue_kd=0.6, respect_needs_only=False):
    """Return sorted list of recommended players with scores & reasons."""
    remaining = [p for p in ordered_players if p["player_key"] not in drafted_set]
    POS = ("RB","WR","QB","TE","DEF","K")

    # counts by pos for scarcity
    counts = {pos: 0 for pos in POS}
    for p in remaining:
        poss = set(p.get("eligible_positions") or [])
        dp = p.get("display_position")
        if dp: poss.add(dp)
        for pos in POS:
            if pos in poss:
                counts[pos] += 1
    max_count = max(counts.values()) if counts else 1

    def best_pos_and_score(p):
        poss = list(p.get("eligible_positions") or [])
        dp = p.get("display_position")
        if dp and dp not in poss:
            poss.append(dp)
        poss = [pos for pos in poss if pos in POS]
        if not poss:
            return None
        best = None
        for pos in poss:
            if respect_needs_only and needs.get(pos, 0) <= 0:
                continue
            base = max(1, 1000 - int(p.get("rank_index", 1000)))  # inverted OR rank; higher is better
            need_bonus = need_weight if needs.get(pos, 0) > 0 else 0.0
            scarcity_ratio = 0.0 if max_count == 0 else (1.0 - (counts.get(pos, 0) / float(max_count)))
            scarcity_bonus = scarcity_weight * scarcity_ratio
            deval = devalue_kd if pos in {"K","DEF"} else 1.0
            score = base * (1.0 + need_bonus + scarcity_bonus) * deval
            reasons = []
            if need_bonus > 0: reasons.append(f"starting need at {pos}")
            if scarcity_ratio > 0.2: reasons.append("positional scarcity")
            best = max(best or (-1, None, None), (score, pos, ", ".join(reasons)), key=lambda t: t[0])
        if best is None and respect_needs_only:
            # fallback: allow any position if needs-only filtered all
            return best_pos_and_score({**p, "eligible_positions": poss})
        return best

    recs = []
    for p in remaining[: max(300, recommend_top * 5)]:
        best = best_pos_and_score(p)
        if not best:
            continue
        score, pos, why = best
        recs.append({
            "name": p.get("name"),
            "player_key": p.get("player_key"),
            "team": p.get("team"),
            "display_position": p.get("display_position"),
            "used_position": pos,
            "rank_index": p.get("rank_index"),
            "score": round(float(score), 3),
            "why": why or "best player available",
        })
    recs.sort(key=lambda x: (-x["score"], x.get("rank_index", 9999)))
    return recs[:recommend_top]

# ----------------- main -----------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build draft context; optionally refresh live endpoints and compute next-pick helpers.")
    parser.add_argument("--live-standings", action="store_true", help="Fetch latest standings")
    parser.add_argument("--live-teams", action="store_true", help="Fetch latest teams")
    parser.add_argument("--live-draftresults", action="store_true", help="Fetch latest draftresults (recommended during draft)")
    parser.add_argument("--include-free-agents", action="store_true", help="Include any previously saved free_agents_*.json references")
    parser.add_argument("--league-key", type=str, default="", help="Override league key (e.g., 461.l.386172). If not provided, falls back to resolve_league_key_from_standings().")

    # Next-pick & recommendations
    parser.add_argument("--update-for-pick", action="store_true", help="Also write ready_for_pick.json (remaining players + roster needs)")
    parser.add_argument("--refresh-players", action="store_true", help="Refresh ALL players cache (slower)")
    parser.add_argument("--overall-limit", type=int, default=50, help="Top remaining overall to include in summary")
    parser.add_argument("--by-pos-limit", type=int, default=20, help="Top remaining per position to include in summary")

    parser.add_argument("--recommend", action="store_true", help="Write recommendations.json with suggested next picks (BPA × needs × scarcity)")
    parser.add_argument("--recommend-top", type=int, default=12, help="How many recommendations to output")
    parser.add_argument("--need-weight", type=float, default=0.7, help="Weight for starting-slot needs (0-2)")
    parser.add_argument("--scarcity-weight", type=float, default=0.3, help="Weight for positional scarcity (0-2)")
    parser.add_argument("--devalue-kd", type=float, default=0.6, help="Multiplier to devalue K/DEF")
    parser.add_argument("--respect-needs-only", action="store_true", help="Exclude positions with no remaining starting need")
    parser.add_argument("--emit-prompts", action="store_true", help="Write prefilled prompt text files (quick and full) into data/")
    parser.add_argument("--prompt-last-picks", type=int, default=10, help="How many of the most recent draft picks to include in the full prompt")
    parser.add_argument("--prompt-dir", type=str, default="", help="Directory to write prompts; defaults to data/")

    args = parser.parse_args()

    # Optionally refresh changing endpoints first
    tokens = None
    access = None
    league_key = args.league_key.strip() if getattr(args, "league_key", "") else None

    def ensure_auth():
        global tokens, access, league_key
        if access is None:
            tokens = load_tokens()
            access = tokens["access_token"]
            # Only resolve if no CLI override was provided
            if not league_key:
                league_key = resolve_league_key_from_standings()

    if args.live_standings or args.update_for_pick or args.recommend:
        ensure_auth()
        data = get_json(f"{API_BASE}/league/{league_key}/standings?format=json", access)
        save_json(data, DATA_DIR / "standings.json")
        print(f"Refreshed data/standings.json (league_key={league_key})")

    if args.live_teams or args.update_for_pick or args.recommend:
        ensure_auth()
        data = get_json(f"{API_BASE}/league/{league_key}/teams?format=json", access)
        save_json(data, DATA_DIR / "teams.json")
        print(f"Refreshed data/teams.json (league_key={league_key})")

    if args.live_draftresults or args.update_for_pick or args.recommend:
        ensure_auth()
        data = get_json(f"{API_BASE}/league/{league_key}/draftresults?format=json", access)
        save_json(data, DATA_DIR / "draftresults.json")
        print(f"Refreshed data/draftresults.json (league_key={league_key})")

    # Load (possibly refreshed) files
    standings = _read(DATA_DIR / "standings.json")
    settings  = _read(DATA_DIR / "settings.json")
    teams     = _read(DATA_DIR / "teams.json")
    draft     = _read(DATA_DIR / "draftresults.json")

    # Collect any free agent dumps you created
    free_agents_raw = {}
    if args.include_free_agents:
        fa_files = sorted(glob.glob(str(DATA_DIR / "free_agents_*.json")))
        for f in fa_files:
            tag = Path(f).stem.replace("free_agents_", "")
            free_agents_raw[tag] = _read(Path(f))

    # Base context construction
    league_meta = {
        "league_key":   _safe(standings, ["fantasy_content","league",0,"league_key"]),
        "league_id":    _safe(standings, ["fantasy_content","league",0,"league_id"]),
        "name":         _safe(standings, ["fantasy_content","league",0,"name"]),
        "season":       _safe(standings, ["fantasy_content","league",0,"season"]),
        "num_teams":    _safe(standings, ["fantasy_content","league",0,"num_teams"]),
        "draft_status": _safe(standings, ["fantasy_content","league",0,"draft_status"]),
        "current_week": _safe(standings, ["fantasy_content","league",0,"current_week"]),
        "start_date":   _safe(standings, ["fantasy_content","league",0,"start_date"]),
    }

    roster_positions = _safe(settings, ["fantasy_content","league",1,"settings",0,"roster_positions"])
    scoring_settings = _safe(settings, ["fantasy_content","league",1,"settings",0,"scoring_settings"])

    team_list = []
    try:
        tnodes = teams["fantasy_content"]["league"][1]["teams"]
        tcount = int(tnodes["count"])
        for i in range(tcount):
            t = tnodes[str(i)]["team"]
            hdr = t[0]
            team_id = next((o["team_id"] for o in hdr if isinstance(o, dict) and "team_id" in o), None)
            name    = next((o["name"]    for o in hdr if isinstance(o, dict) and "name" in o), None)
            owned_by_current = next((o.get("is_owned_by_current_login") for o in hdr if isinstance(o, dict) and "is_owned_by_current_login" in o), 0)
            mgrs = next((o["managers"] for o in hdr if isinstance(o, dict) and "managers" in o), [])
            nickname = None
            if mgrs and isinstance(mgrs, list):
                m = mgrs[0].get("manager", {})
                nickname = m.get("nickname")
            team_list.append({
                "team_id": team_id,
                "name": name,
                "manager": nickname,
                "is_current_login_team": 1 if (owned_by_current == 1 or owned_by_current == "1") else 0
            })
    except Exception:
        pass

    draft_picks_count = _safe(draft, ["fantasy_content","league",1,"draft_results","count"], 0)
    draftresults_raw_present = draft is not None

    free_agents_index = {}
    for tag, blob in free_agents_raw.items():
        free_agents_index[tag] = {"pages": blob.get("pages", 0) if isinstance(blob, dict) else 0}

    context = {
        "league": league_meta,
        "roster_positions_raw": roster_positions,
        "scoring_settings_raw": scoring_settings,
        "teams": team_list,
        "draft": {
            "picks_count": int(draft_picks_count) if draft_picks_count is not None else 0,
            "has_raw": draftresults_raw_present,
        },
        "free_agents_sources": free_agents_index,
    }

    out = DATA_DIR / "context_for_draft.json"
    out.write_text(json.dumps(context, indent=2))
    print(f"Wrote {out}")

    # ----------------- next-pick & recommendations -----------------
    if args.update_for_pick or args.recommend or args.emit_prompts:
        fa_all_path = DATA_DIR / "free_agents_ALL.json"
        players_cache = _read(fa_all_path) if fa_all_path.exists() else None
        needs_players_refresh = (
            args.refresh_players
            or (players_cache is None)
            or (players_cache.get("league_key") != league_key)
        )
        if needs_players_refresh:
            if players_cache and players_cache.get("league_key") and players_cache.get("league_key") != league_key:
                print(f"Detected players cache for different league ({players_cache.get('league_key')}), refreshing for {league_key}...")
            else:
                print("Refreshing players cache (ALL)... this may take a minute")
            ensure_auth()
            players_cache = _fetch_players_cache(access, league_key)

        ordered_players, players_index = _flatten_player_cache(players_cache)
        # If we're going to emit prompts, we may need recommendations even if --recommend wasn't set
        will_need_recs = bool(args.recommend or args.emit_prompts)
        drafted_set, all_picks = _extract_drafted_set(draft)

        my_team_key = None
        try:
            teams_json = _read(DATA_DIR / "teams.json")
            my_team_key = _compute_my_team_key(teams_json) if teams_json else None
        except Exception:
            pass
        my_picks = [d for d in all_picks if d.get("team_key") == my_team_key]

        # Build my roster with resolved names/positions
        my_roster = []
        for d in my_picks:
            pk = d.get("player_key")
            meta = players_index.get(pk, {})
            my_roster.append({
                "player_key": pk,
                "name": meta.get("name"),
                "team": meta.get("team"),
                "display_position": meta.get("display_position"),
                "eligible_positions": meta.get("eligible_positions"),
                "rank_index": meta.get("rank_index"),
            })

        needs = _summarize_my_needs(settings, my_picks, players_index)
        overall, by_pos = _top_remaining(ordered_players, drafted_set, limit=args.overall_limit, by_pos_limit=args.by_pos_limit)

        league_meta_small = {
            "league_key": league_meta.get("league_key"),
            "season": league_meta.get("season"),
            "num_teams": league_meta.get("num_teams"),
            "draft_status": league_meta.get("draft_status"),
        }
        summary = {
            "league": league_meta_small,
            "my_team_key": my_team_key,
            "my_picks_count": len(my_picks),
            "draft_picks_count": len(all_picks),
            "needs_starting_slots": needs,
            "my_roster": my_roster,
            "top_remaining_overall": overall,
            "top_remaining_by_position": by_pos,
        }
        out_summary = DATA_DIR / "ready_for_pick.json"
        save_json(summary, out_summary)
        print(f"Wrote {out_summary}")

        # Compute recommendations if requested or needed for prompts
        recs = None
        if will_need_recs:
            recs = _recommendations(
                ordered_players,
                drafted_set,
                needs,
                recommend_top=args.recommend_top,
                need_weight=args.need_weight,
                scarcity_weight=args.scarcity_weight,
                devalue_kd=args.devalue_kd,
                respect_needs_only=args.respect_needs_only,
            )
            out_recs = DATA_DIR / "recommendations.json"
            save_json({
                "params": {
                    "recommend_top": args.recommend_top,
                    "need_weight": args.need_weight,
                    "scarcity_weight": args.scarcity_weight,
                    "devalue_kd": args.devalue_kd,
                    "respect_needs_only": bool(args.respect_needs_only),
                },
                "needs": needs,
                "recommendations": recs,
            }, out_recs)
            print(f"Wrote {out_recs}")

        # Optionally emit ready-to-paste prompts
        if args.emit_prompts:
            # Decide output dir
            prompt_dir = Path(args.prompt_dir) if args.prompt_dir else DATA_DIR
            prompt_dir.mkdir(parents=True, exist_ok=True)

            # Prepare JSON strings
            summary_json = json.dumps(summary, indent=2)
            recs_bundle = None
            if recs is not None:
                recs_bundle = json.dumps({
                    "params": {
                        "recommend_top": args.recommend_top,
                        "need_weight": args.need_weight,
                        "scarcity_weight": args.scarcity_weight,
                        "devalue_kd": args.devalue_kd,
                        "respect_needs_only": bool(args.respect_needs_only),
                    },
                    "needs": needs,
                    "recommendations": recs,
                }, indent=2)
            # Last N picks snippet
            last_n = max(0, int(args.prompt_last_picks))
            last_picks_snippet = ""
            try:
                dr = draft["fantasy_content"]["league"][1]["draft_results"]
                cnt = int(dr["count"])
                tail = []
                for i in range(max(0, cnt - last_n), cnt):
                    tail.append(dr[str(i)]["draft_result"])
                last_picks_snippet = json.dumps({"last_picks": tail}, indent=2)
            except Exception:
                last_picks_snippet = "{}"

            # Roster positions snippet (raw to keep full fidelity)
            roster_snippet = json.dumps(roster_positions, indent=2)

            # Quick prompt text
            quick_text = (
                "You are my fantasy football draft assistant. Recommend my next pick from the candidates below.\n\n"
                "Context (model rules):\n"
                "- Choose the single best pick for my next turn, plus 2 alternates. My team is Pain In The Ash.\n"
                "- Prioritize Best Player Available (Yahoo O-Rank), then adjust for my remaining starting needs and positional scarcity.\n"
                "- Do NOT suggest any player not present in the provided list.\n"
                "- Avoid K/DEF unless they meaningfully outrank skill players given my needs and scarcity.\n"
                "- Keep it short and decisive.\n\n"
                "Data (recommendations bundle):\n" + (recs_bundle or "{}") + "\n\n"
                "Output exactly in this format:\n"
                "1) PICK: <Name — Pos, Team>  — 1–2 sentences why (need fit, scarcity, value)\n"
                "2) ALT:  <Name — Pos, Team>  — 1 sentence why\n"
                "3) ALT:  <Name — Pos, Team>  — 1 sentence why\n"
            )

            # Full prompt text
            full_text = (
                "You are my fantasy football draft assistant. I’m on the clock in a draft. My team is 'Undercats & dogs'. Recommend my next pick using the JSON context below and pull the settings saved in the settings.json file if you need to know which type of draft we are using and the settings for the league..\n\n"
                "Constraints & rules:\n"
                "- Only recommend players that appear in the ‘top_remaining_overall’ or ‘top_remaining_by_position’ lists.\n"
                "- Optimize for: (1) BPA by Yahoo O-Rank, (2) filling remaining STARTING slots (QB/RB/WR/TE first), "
                "(3) positional scarcity among remaining players.\n"
                "- De-emphasize K/DEF unless my needs are filled and the K/DEF candidate is a clear outlier.\n"
                "- Be concise and decisive.\n\n"
                "- Pull in player information and stats from the internet as well to guide your decision on optimal draft picks. For example, factor in injuries and consider the type of injury and if it is serious enough to impact their playing for the season, current events like marital scandals or legal troubles, etc.\n\n"
                "Primary context (ready_for_pick):\n" + summary_json + "\n\n"
                "Optional additional context:\n"
                "- Roster positions (from settings):\n" + roster_snippet + "\n\n"
                f"- Last {last_n} picks: \n" + last_picks_snippet + "\n\n"
                "Output exactly in this format:\n"
                "1) PICK: <Name — Pos, Team>  — 1–2 sentences why (value + roster need + scarcity)\n"
                "2) ALT:  <Name — Pos, Team>  — 1 sentence why\n"
                "3) ALT:  <Name — Pos, Team>  — 1 sentence why\n"
                "Also add a one-liner: Next-pick plan (who to target on the following turn).\n"
            )

            (prompt_dir / "prompt_quick.txt").write_text(quick_text)
            (prompt_dir / "prompt_full.txt").write_text(full_text)
            print(f"Wrote {(prompt_dir / 'prompt_quick.txt')} and {(prompt_dir / 'prompt_full.txt')}")
