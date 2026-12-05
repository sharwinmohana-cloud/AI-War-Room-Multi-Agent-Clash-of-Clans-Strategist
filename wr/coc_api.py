"""Clash of Clans official API client (real troop/hero/spell levels).
Keys are IP-whitelisted; at a venue use the RoyaleAPI proxy:
  COC_API_BASE=https://cocproxy.royaleapi.dev/v1  and whitelist 45.79.218.79 on your key.
Falls back to the cached copy or the sample player so the demo works offline."""
import json
import os
from pathlib import Path
from urllib.parse import quote

import requests

from .gamedata import ROOT, norm

BASE = os.environ.get("COC_API_BASE", "https://api.clashofclans.com/v1")
CACHE = ROOT / "data" / "cache"
SAMPLE = ROOT / "data" / "sample_player.json"


def fetch_player(tag, token=None):
    token = token or os.environ.get("COC_API_TOKEN")
    tag = "#" + tag.strip().lstrip("#").upper()
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{tag[1:]}.json"
    if token:
        try:
            r = requests.get(f"{BASE}/players/{quote(tag)}", headers={"Authorization": f"Bearer {token}"}, timeout=10)
            r.raise_for_status()
            cache.write_text(r.text, encoding="utf-8")
            return r.json(), "live API"
        except Exception as e:  # noqa
            src = f"cache (API failed: {str(e)[:60]})"
    else:
        src = "cache (no API token)"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8")), src
    return json.loads(SAMPLE.read_text(encoding="utf-8")), "sample player (offline)"


def summarise(raw, heroes_upgrading=()):
    home = lambda xs: [x for x in xs if x.get("village", "home") == "home"]  # noqa
    troops = {norm(t["name"]): t["level"] for t in home(raw.get("troops", []))
              if not t["name"].lower().startswith(("super", "sneaky", "rocket", "inferno dragon", "ice hound"))}
    spells = {norm(s["name"]).replace("_spell", ""): s["level"] for s in home(raw.get("spells", []))}
    heroes = {norm(h["name"]): h["level"] for h in home(raw.get("heroes", []))}
    up = [norm(h) for h in heroes_upgrading]
    return {"name": raw.get("name"), "tag": raw.get("tag"), "th": raw.get("townHallLevel"),
            "troops": troops, "spells": spells, "heroes": heroes,
            "heroes_upgrading": up, "heroes_available": [h for h in heroes if h not in up]}


def _parse_time(s):
    """CoC API time format: 20261204T120000.000Z"""
    from datetime import datetime, timezone
    return datetime.strptime(s, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc)


def _get(path, token):
    r = requests.get(f"{BASE}{path}", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def war_windows(clan_tag, token=None, now=None):
    """War windows (hours from now) when heroes must be AVAILABLE: current war's battle day
    and every Clan War League round that hasn't ended. Returns (windows, info)."""
    from datetime import datetime, timezone
    token = token or os.environ.get("COC_API_TOKEN")
    if not token:
        raise ValueError("A Clash of Clans API token is needed to read the war schedule")
    tag = quote("#" + clan_tag.strip().lstrip("#").upper())
    now = now or datetime.now(timezone.utc)
    hours = lambda t: (t - now).total_seconds() / 3600  # noqa
    windows, info = [], []
    war = _get(f"/clans/{tag}/currentwar", token)
    if war and war.get("state") in ("preparation", "inWar"):
        s, e = _parse_time(war["startTime"]), _parse_time(war["endTime"])
        windows.append([round(max(0.0, hours(s)), 2), round(hours(e), 2)])
        info.append(f"Regular war vs {war.get('opponent', {}).get('name', '?')} ({war['state']})")
    league = _get(f"/clans/{tag}/currentwar/leaguegroup", token)
    if league and league.get("state") in ("preparation", "inWar"):
        for rnd in league.get("rounds", []):
            for wt in rnd.get("warTags", []):
                if wt == "#0":
                    continue
                w = _get(f"/clanwarleagues/wars/{quote(wt)}", token)
                if not w or "startTime" not in w:
                    continue
                if tag.replace("%23", "#") not in (w.get("clan", {}).get("tag"), w.get("opponent", {}).get("tag")):
                    continue
                s, e = _parse_time(w["startTime"]), _parse_time(w["endTime"])
                if hours(e) > 0:
                    windows.append([round(max(0.0, hours(s)), 2), round(hours(e), 2)])
        info.append(f"Clan War League ({league['state']}), {len(league.get('rounds', []))} rounds")
    windows.sort()
    merged = []
    for w in windows:
        if merged and w[0] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], w[1])
        else:
            merged.append(w)
    return merged, info or ["No active war or league found"]
