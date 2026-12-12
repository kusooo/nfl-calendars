# NFL calendars

Auto-updating `.ics` calendars built from ESPN's public schedule API:

| Calendar | File |
|---|---|
| Philadelphia Eagles (regular season + playoffs) | `calendars/eagles.ics` |
| Houston Texans (regular season + playoffs) | `calendars/texans.ics` |
| NFL Playoffs + Super Bowl | `calendars/playoffs.ics` |
| NFL Prime Time (Thu/Sun/Mon night + Christmas; no international games) | `calendars/primetime.ics` |
| NFL Big Games (the playoffs and prime-time calendars combined) | `calendars/nfl-big-games.ics` |
| Big College Football Games (CFP, top-10 vs top-10, Power 4 title games, big rivalries; no Oregon or Houston games) | `calendars/cfb-big-games.ics` |
| Big Boxing Fights (big names and undisputed fights) | `calendars/boxing.ics` |

The playoffs, prime-time and NFL Big Games calendars leave out Eagles and Texans games, since those are already on the team calendars (so nothing shows twice).

A GitHub Action rebuilds them daily: final scores go into event titles, flexed kickoff times update, playoff matchups fill in as they're set, and the season rolls over every March automatically. Each calendar keeps the previous season too, so nothing disappears between the rollover and the May schedule release. Games without a set kickoff show as all-day "time TBD" events.

What's in each event:
- **Titles** stay simple: `HOU @ TEN`. Descriptions add TV, division/rivalry notes, current records and the betting line once it's posted (about a week out).
- **Finished games:** the final score. On the team calendars, the description has a recap: result, record and next opponent.
- **Bye weeks:** an all-day "Eagles bye (Week 10)" event on the team calendars.

## College football and boxing

`build_extras.py` builds the two extra calendars, at most 3 events per day (Central time), biggest first:

- **Big College Football Games** (ESPN's public API): every College Football Playoff game, top-10 vs top-10 games, SEC/Big Ten/Big 12/ACC championship games, and the rivalries in `CFB_RIVALRIES`. Titles show AP ranks, like `#3 TEX vs #1 UGA`. Oregon and Houston games are left out (`CFB_EXCLUDE`), since those teams have their own calendars.
- **Big Boxing Fights** ([TheSportsDB](https://www.thesportsdb.com)'s free API): fights with a name from `BIG_NAMES` in the bout, or described as undisputed. The time shown is when the card starts; the main event usually starts 2-3 hours later. The free API is rate limited, so the boxing schedule refreshes about once a day and is saved in `boxing.json`.

Edit `BIG_NAMES`, `CFB_RIVALRIES`, `CFB_EXCLUDE` or `MAX_PER_DAY` in `build_extras.py` to change what makes the cut.

## Recap notifications

After each Eagles or Texans game, the workflow opens (and immediately closes) a GitHub issue with the recap, so GitHub notifies you. To get these by email or push, keep **Watch → All Activity** on the repo and turn on email/mobile under github.com/settings/notifications.

## Setup

1. Push this folder to a **public** GitHub repo.
2. On GitHub: **Actions → Update NFL calendars → Run workflow** (and enable Actions if prompted).

## Subscribe

Use these URLs:

```
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/eagles.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/texans.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/playoffs.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/primetime.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/nfl-big-games.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/cfb-big-games.ics
https://raw.githubusercontent.com/kusooo/nfl-calendars/main/calendars/boxing.ics
```

- **Google Calendar:** Other calendars → **+** → From URL. (Google refreshes subscribed feeds every 12–24 h.)
- **Apple Calendar:** File → New Calendar Subscription. On iPhone: Settings → Calendar → Accounts → Add Subscribed Calendar.
- **Outlook:** Add calendar → Subscribe from web.

## Adding teams

Add entries to `TEAMS` and `TEAM_CALENDAR_NAMES` in `build_calendars.py` with the ESPN team id (found in `https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams`).
