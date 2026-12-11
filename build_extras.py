#!/usr/bin/env python3
"""Build two extra .ics calendars that fill the gaps around the team calendars:

- calendars/cfb-big-games.ics: the biggest college football games (CFP games, top-10 vs
  top-10, Power 4 championship games and big rivalries), from ESPN's public API.
  Oregon and Houston games are left out (they're on their own team calendars).
- calendars/boxing.ics: big-name boxing fights, from TheSportsDB's free API.

At most MAX_PER_DAY games/fights per day (Central time), biggest first.

Stdlib only. Run: python3 build_extras.py [--force-boxing]
"""
import argparse
import json
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from build_calendars import broadcasts, build_ics, comp, fetch, vevent

ROOT = Path(__file__).parent
CT = ZoneInfo("America/Chicago")
MAX_PER_DAY = 3

# ---------- college football ----------

CFB_API = "https://site.api.espn.com/apis/site/v2/sports/football/college-football"
CFB_REG_WEEKS = range(1, 16)
CFB_GAME_LENGTH = timedelta(hours=3, minutes=30)

# ESPN team ids left out because they already have their own calendars
CFB_EXCLUDE = {"2483": "Oregon", "248": "Houston"}

# Rivalries by ESPN team ids -> (name, weight). Weight 100 = marquee, 60 = big.
CFB_RIVALRIES = {
    frozenset({"194", "130"}): ("The Game", 100),            # Ohio State-Michigan
    frozenset({"333", "2"}): ("Iron Bowl", 100),              # Alabama-Auburn
    frozenset({"251", "201"}): ("Red River Rivalry", 100),    # Texas-Oklahoma
    frozenset({"251", "245"}): ("Lone Star Showdown", 100),   # Texas-Texas A&M
    frozenset({"349", "2426"}): ("Army-Navy", 100),
    frozenset({"30", "87"}): ("USC-Notre Dame", 100),
    frozenset({"61", "57"}): ("Georgia-Florida", 100),
    frozenset({"228", "2579"}): ("Palmetto Bowl", 60),        # Clemson-South Carolina
    frozenset({"57", "52"}): ("Sunshine Showdown", 60),       # Florida-Florida State
    frozenset({"145", "344"}): ("Egg Bowl", 60),              # Ole Miss-Mississippi State
    frozenset({"333", "99"}): ("Alabama-LSU", 60),
    frozenset({"333", "2633"}): ("Third Saturday in October", 60),  # Alabama-Tennessee
    frozenset({"61", "59"}): ("Clean, Old-Fashioned Hate", 60),     # Georgia-Georgia Tech
    frozenset({"26", "30"}): ("UCLA-USC", 60),
    frozenset({"2294", "135"}): ("Floyd of Rosedale", 60),    # Iowa-Minnesota
    frozenset({"2305", "2306"}): ("Sunflower Showdown", 60),  # Kansas-Kansas State
    frozenset({"264", "265"}): ("Apple Cup", 60),             # Washington-Washington State
    frozenset({"252", "254"}): ("Holy War", 60),              # BYU-Utah
    frozenset({"201", "197"}): ("Bedlam", 60),                # Oklahoma-Oklahoma State
}
POWER4_CHAMPIONSHIPS = ("SEC Championship", "Big Ten Championship", "Big 12 Championship",
                        "ACC Championship")
CFP_ROUNDS = (("National Championship", 400, "CFP National Championship"),
              ("Semifinal", 300, "CFP Semifinal"),
              ("Quarterfinal", 200, "CFP Quarterfinal"),
              ("First Round", 100, "CFP First Round"))


def cfb_season(today=None):
    """College football season year: Aug YYYY - Jan YYYY+1. Rolls over in March."""
    today = today or date.today()
    return today.year if today.month >= 3 else today.year - 1


def cfb_games(year):
    games = []
    for week in CFB_REG_WEEKS:
        games += fetch(f"{CFB_API}/scoreboard?groups=80&seasontype=2&week={week}&dates={year}&limit=300").get("events", [])
    games += fetch(f"{CFB_API}/scoreboard?groups=80&seasontype=3&week=1&dates={year}&limit=300").get("events", [])
    return games


def _rank(c):
    r = (c.get("curatedRank") or {}).get("current")
    return r if isinstance(r, int) and 1 <= r <= 25 else None


def _headline(ev):
    notes = comp(ev).get("notes") or []
    return (notes[0].get("headline") or "") if notes else ""


def _team(c):
    return c.get("team") or {}


def cfb_score(ev):
    """Return (priority, label, reasons) for a big game, or None if it doesn't qualify."""
    cs = comp(ev).get("competitors", [])
    ids = {str(_team(c).get("id", "")) for c in cs}
    if ids & set(CFB_EXCLUDE):
        return None
    ranks = [_rank(c) for c in cs]
    rank_bonus = sum(26 - r for r in ranks if r)
    head = _headline(ev)
    best, label, reasons = None, None, []

    if "College Football Playoff" in head:
        for key, bonus, name in CFP_ROUNDS:
            if key in head:
                bowl = head.split(" at the ", 1)[1] if " at the " in head else None
                bowl = bowl.split(" Presented by")[0].split(" Classic")[0] if bowl else None
                label = f"{name} ({bowl})" if bowl else name
                best = 1000 + bonus
                break
        else:
            label, best = "CFP", 1000
        reasons.append(head)
    if len(ranks) == 2 and all(r and r <= 10 for r in ranks):
        best = max(best or 0, 500)
        reasons.append("Top-10 matchup")
    if any(c in head for c in POWER4_CHAMPIONSHIPS):
        name = next(c for c in POWER4_CHAMPIONSHIPS if c in head)
        best = max(best or 0, 400)
        label = label or name
        reasons.append(name)
    rivalry = CFB_RIVALRIES.get(frozenset(ids))
    if rivalry:
        best = max(best or 0, 200 + rivalry[1])
        reasons.append(f"Rivalry: {rivalry[0]}")
    if best is None:
        return None
    return best + rank_bonus, label, reasons


def _cfb_side(ev, home_away):
    return next((c for c in comp(ev).get("competitors", []) if c.get("homeAway") == home_away), {})


def _cfb_name(c):
    r = _rank(c)
    return (f"#{r} " if r else "") + (_team(c).get("abbreviation") or "TBD")


def _cfb_score_value(c):
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("displayValue")
    return int(float(s)) if s not in (None, "") else None


def _completed(ev):
    return bool(((comp(ev).get("status") or {}).get("type") or {}).get("completed"))


def _start(ev):
    return datetime.strptime(ev["date"].replace("Z", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def _time_valid(ev):
    c = comp(ev)
    return bool(c.get("timeValid", ev.get("timeValid", True)))


def cfb_vevent(ev, label, reasons):
    home, away = _cfb_side(ev, "home"), _cfb_side(ev, "away")
    sep = "vs" if comp(ev).get("neutralSite") else "@"
    if _completed(ev):
        title = f"{_cfb_name(away)} {_cfb_score_value(away)} {sep} {_cfb_name(home)} {_cfb_score_value(home)} (Final)"
    else:
        title = f"{_cfb_name(away)} {sep} {_cfb_name(home)}"
    if label:
        title = f"{label}: {title}"
    if not _time_valid(ev):
        title += " (time TBD)"

    desc = [ev.get("name") or title, "Why it's here: " + "; ".join(dict.fromkeys(reasons))]
    if broadcasts(ev):
        desc.append(f"TV: {broadcasts(ev)}")
    odds = comp(ev).get("odds") or []
    if odds and not _completed(ev):
        o = odds[0]
        line = [o["details"]] if o.get("details") else []
        if o.get("overUnder") is not None:
            line.append(f"O/U {o['overUnder']:g}")
        if line:
            desc.append("Line: " + ", ".join(line))
    if not _completed(ev):
        recs = []
        for c in (away, home):
            summary = next((r.get("summary") for r in c.get("records") or [] if r.get("summary")), None)
            if summary:
                recs.append(f"{_team(c).get('abbreviation')} {summary}")
        if recs:
            desc.append("Records: " + ", ".join(recs))

    venue = comp(ev).get("venue") or {}
    addr = venue.get("address") or {}
    location = ", ".join(x for x in (venue.get("fullName"), addr.get("city"), addr.get("state") or addr.get("country")) if x)
    start = _start(ev)
    return vevent(f"espn-cfb-{ev['id']}", start, title, "\n".join(desc), location,
                  None if _time_valid(ev) else start.astimezone(CT).date(), length=CFB_GAME_LENGTH)


def cap_per_day(scored):
    """scored: list of (priority, start_utc, item). Keep the MAX_PER_DAY biggest per Central-time day."""
    by_day = {}
    for s in scored:
        by_day.setdefault(s[1].astimezone(CT).date(), []).append(s)
    kept = []
    for day_items in by_day.values():
        kept += sorted(day_items, key=lambda s: -s[0])[:MAX_PER_DAY]
    return kept


def build_cfb(out):
    year = cfb_season()
    seen, scored = set(), []
    for season in (year - 1, year):  # keep last season too, like the NFL calendars
        for ev in cfb_games(season):
            if ev["id"] in seen:
                continue
            seen.add(ev["id"])
            result = cfb_score(ev)
            if result:
                scored.append((result[0], _start(ev), (ev, result[1], result[2])))
    entries = [(ev["date"], cfb_vevent(ev, label, reasons))
               for _, _, (ev, label, reasons) in cap_per_day(scored)]
    (out / "cfb-big-games.ics").write_bytes(build_ics("Big College Football Games", entries).encode("utf-8"))
    print(f"cfb-big-games.ics: {len(entries)} events")


# ---------- boxing ----------

SPORTSDB = "https://www.thesportsdb.com/api/v1/json/123"  # free public key
BOXING_LEAGUE = "4445"
BOXING_STATE = ROOT / "boxing.json"
BOXING_LOOKAHEAD_DAYS = 120
BOXING_KEEP_DAYS = 400
BOXING_REFRESH = timedelta(hours=20)   # the free API is rate limited; refresh about once a day
SPORTSDB_DELAY = 2.5                   # seconds between calls (free tier: 30 calls/minute)
SPORTSDB_BACKOFF = 65                  # seconds to wait after "429 Too Many Requests"
FIGHT_LENGTH = timedelta(hours=4)

# A fight goes on the calendar when one of these names is in the bout, or its description
# says it's undisputed. Edit freely; matching ignores case and accents.
BIG_NAMES = [
    "Canelo", "Terence Crawford", "Oleksandr Usyk", "Tyson Fury", "Anthony Joshua",
    "Naoya Inoue", "Shakur Stevenson", "Gervonta Davis", "Devin Haney", "Ryan Garcia",
    "Teofimo Lopez", "Artur Beterbiev", "Dmitry Bivol", "Jake Paul", "David Benavidez",
    "Errol Spence", "Deontay Wilder", "Daniel Dubois", "Joseph Parker", "Jaron Ennis",
    "Junto Nakatani", "Jesse Rodriguez", "Moses Itauma", "Agit Kabayel", "Jai Opetaia",
    "Vasiliy Lomachenko", "Jermell Charlo", "Conor Benn", "Chris Eubank",
    "Katie Taylor", "Amanda Serrano", "Claressa Shields",
    "Floyd Mayweather", "Manny Pacquiao", "Mike Tyson",
]
BIG_KEYWORDS = ["undisputed"]


def _plain(text):
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def is_big_fight(e):
    bout, about = _plain(e.get("strEvent")), _plain(e.get("strDescriptionEN"))
    return any(_plain(n) in bout for n in BIG_NAMES) or any(k in about for k in BIG_KEYWORDS)


def sportsdb_get(url, attempts=4):
    """GET from TheSportsDB, waiting out its rate limit instead of burning retries on it."""
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "nfl-calendars/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if attempt == attempts - 1:
                raise RuntimeError(f"failed to fetch {url}: {e}") from e
            if e.code == 429:
                try:
                    wait = int(e.headers.get("Retry-After") or SPORTSDB_BACKOFF)
                except ValueError:
                    wait = SPORTSDB_BACKOFF
                print(f"boxing: rate limited, waiting {wait}s", file=sys.stderr)
                time.sleep(min(max(wait, 5), 120))
            else:
                time.sleep(5 * (attempt + 1))
        except Exception as e:  # noqa: BLE001
            if attempt == attempts - 1:
                raise RuntimeError(f"failed to fetch {url}: {e}") from e
            time.sleep(5 * (attempt + 1))


def refresh_boxing(state, force=False):
    fetched = state.get("fetched_at")
    now = datetime.now(timezone.utc)
    if not force and fetched and now - datetime.fromisoformat(fetched) < BOXING_REFRESH:
        print("boxing: fetched recently, using saved schedule")
        return state
    events = state.setdefault("events", {})
    today = now.date()
    failures = 0
    for offset in range(-2, BOXING_LOOKAHEAD_DAYS + 1):
        day = (today + timedelta(days=offset)).isoformat()
        try:
            data = sportsdb_get(f"{SPORTSDB}/eventsday.php?d={day}&l={BOXING_LEAGUE}")
        except RuntimeError as err:
            failures += 1
            print(f"boxing: skipped {day}: {err}", file=sys.stderr)
            time.sleep(SPORTSDB_DELAY)
            continue
        # Replace what we had for this day, so moved or cancelled fights drop off.
        for eid in [k for k, v in events.items() if v.get("dateEvent") == day]:
            del events[eid]
        for e in data.get("events") or []:
            if e.get("idLeague") == BOXING_LEAGUE and e.get("dateEvent") == day:
                events[e["idEvent"]] = {k: e.get(k) for k in (
                    "idEvent", "strEvent", "strTimestamp", "dateEvent", "dateEventLocal", "strTime",
                    "strVenue", "strCity", "strCountry", "strDescriptionEN", "strPostponed", "strStatus")}
        time.sleep(SPORTSDB_DELAY)
    cutoff = (today - timedelta(days=BOXING_KEEP_DAYS)).isoformat()
    for eid in [k for k, v in events.items() if (v.get("dateEvent") or "") < cutoff]:
        del events[eid]
    if failures <= 10:
        state["fetched_at"] = now.isoformat(timespec="seconds")
    return state


def fight_start(e):
    ts = e.get("strTimestamp")
    if ts and e.get("strTime"):
        return datetime.fromisoformat(ts.replace("Z", "")).replace(tzinfo=timezone.utc), True
    d = date.fromisoformat(e.get("dateEventLocal") or e["dateEvent"])
    return datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc), False


def fight_vevent(e):
    start, timed = fight_start(e)
    title = e.get("strEvent") or "Boxing"
    if (e.get("strPostponed") or "").lower() == "yes":
        title = "POSTPONED: " + title
    desc = []
    if timed:
        desc.append("Start time is for the card; the main event usually starts 2-3 hours later.")
    else:
        desc.append("Start time not announced yet.")
    if e.get("strDescriptionEN"):
        desc += ["", e["strDescriptionEN"].strip()]
    location = ", ".join(x for x in (e.get("strVenue"), e.get("strCity"), e.get("strCountry")) if x)
    return vevent(f"tsdb-boxing-{e['idEvent']}", start, title, "\n".join(desc), location,
                  None if timed else start.date(), length=FIGHT_LENGTH)


def build_boxing(out, force=False):
    state = json.loads(BOXING_STATE.read_text()) if BOXING_STATE.exists() else {}
    state = refresh_boxing(state, force)
    BOXING_STATE.write_text(json.dumps(state, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    scored = [(1, fight_start(e)[0], e) for e in state.get("events", {}).values() if is_big_fight(e)]
    entries = [(fight_start(e)[0].strftime("%Y-%m-%dT%H:%M"), fight_vevent(e)) for _, _, e in cap_per_day(scored)]
    (out / "boxing.ics").write_bytes(build_ics("Big Boxing Fights", entries).encode("utf-8"))
    print(f"boxing.ics: {len(entries)} events")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "calendars"))
    p.add_argument("--force-boxing", action="store_true", help="refresh boxing even if fetched recently")
    args = p.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, build in (("college football", lambda: build_cfb(out)),
                        ("boxing", lambda: build_boxing(out, args.force_boxing))):
        try:
            build()
        except Exception as err:  # noqa: BLE001 - one feed failing shouldn't stop the other
            failed = True
            print(f"{name} calendar failed: {err}", file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
