### INF601 - Advanced Programming in Python
### Ray Bednara
### Final Project


# Golf Buddies

A Django web app for playing golf games with your friends, backed by
[GolfCourseAPI](https://golfcourseapi.com) course data and an MCP server so
Claude can search courses, set up games, enter scores, and report winners.

## Description

Golf Buddies picks a course, keeps score hole by hole for everyone in the group,
and works out the results for several game formats at once, using each player's
handicap. Players can be registered users, who can see every game they were
tagged in, or guest placeholders for friends without an account.

**Features** (planned; filled in as each piece lands)
* Register / login with a profile that holds your handicap index
* Course search and import from GolfCourseAPI, cached locally to respect the daily request limit
* Favorite courses and a "pick a course for me" random picker
* Games with tagged users and guest players, teams, and multiple formats per game
* Formats: stroke play (gross/net), Stableford, skins, match play, Nassau,
  2v2 best ball, scramble, Wolf, Vegas, Bingo Bango Bongo
* Mobile-friendly hole-by-hole score entry and live leaderboards
* An MCP server (FastMCP, stdio) exposing the same features as tools for Claude,
  using a personal token from your profile page

**Project structure**
* `golfbuddies/` &mdash; project settings (read from `.env`) and root URLconf
* `accounts/` &mdash; registration, login, profiles
* `courses/` &mdash; course models, GolfCourseAPI client and cache, course pages
* `games/` &mdash; games, players, scores, handicaps, and the scoring engines
* `golfmcp/` &mdash; the MCP server and its `run_mcp` management command
* `templates/`, `static/` &mdash; Bootstrap 5 templates and small CSS/JS additions

## Getting Started

### Dependencies

* Python 3.13
* pip install all items found in requirements.txt
* A GolfCourseAPI key from https://golfcourseapi.com (the free tier allows 35 requests per day)

### Installing

* Clone or download this repository
* From the project root, create and activate a virtual environment:
```
python -m venv .venv
.venv\Scripts\activate
```
* Install dependencies:
```
pip install -r requirements.txt
```

### Configuration

Settings are read from environment variables, or from a `.env` file in the
project root. `.env` is gitignored, so secrets are never committed.

* Copy `.env.example` to `.env`
* Set `DJANGO_SECRET_KEY` (the example file shows a one-line command that generates one)
* Set `GOLFCOURSE_API_KEY` to your GolfCourseAPI key
* Set `GOLFCOURSE_API_DAILY_LIMIT` to your plan's daily request limit (35 on the free tier)

### Database Initialization

* Apply migrations to create the SQLite database:
```
python manage.py migrate
```
* Create an admin account for `/admin/`:
```
python manage.py createsuperuser
```

### Executing program

```
python manage.py runserver
```
* Open a browser to http://127.0.0.1:8000/

### Running tests

```
python manage.py test
```

## Using Golf Buddies from Claude (MCP)

Golf Buddies includes its own MCP server, so Claude can search courses, set up
games, enter scores and report winners for you, for example "start a skins game
at Smoky Hill with @mike and a guest named Sam" or "I made a 4 on 7, Mike a 5".
The server runs on your machine with `python manage.py run_mcp` and uses the same
database as the website. Claude starts it itself once it's registered.

### Connecting Claude Code

1. Start the site (`python manage.py runserver`), log in, and open **Profile**.
2. Under **Claude access (MCP)**, choose **Make a token**. The token is shown
   only once, together with a ready-to-run command for your machine.
3. Run that command in a terminal. It looks like this:
```
claude mcp add golf-buddies --scope user -e GOLF_MCP_TOKEN=<your token> -- "<project>\.venv\Scripts\python.exe" "<project>\manage.py" run_mcp
```
4. Check it's connected:
```
claude mcp list
```
5. Ask Claude something like "Who am I in Golf Buddies?" or "What games do I have going?"

If you make a new token later, run `claude mcp remove golf-buddies --scope user`
before adding the server again with the new command. Other MCP clients, such as
Claude Desktop, can use the JSON settings shown under the command on the profile page.

### Tools

| Tool | What it does |
|------|--------------|
| `whoami` | Who Claude is acting as, and how many GolfCourseAPI requests are left today |
| `search_courses` | Finds courses: saved ones first, then GolfCourseAPI (cached for a week) |
| `get_course` | A course and its tees; given a GolfCourseAPI id, saves the course first |
| `list_favorite_courses` / `pick_random_course` | Your favorites, or a random pick from them |
| `list_formats` | Every game format, its line-up rules and options |
| `create_game` | Sets up a game: course, tee, players (`@username` or guest names), teams and formats |
| `list_my_games` / `get_game` / `get_hole` | Your games, a full scorecard, or one hole with handicap strokes |
| `enter_hole_scores` / `enter_scorecard` | Saves scores by player name, for one hole or a whole card |
| `record_hole_decision` | Per-hole calls, such as the Wolf's partner or who got Bingo, Bango and Bongo |
| `get_leaderboard` | Standings, summaries and winners for every format |
| `finish_game` | Finishes a game (creator only) and reports the winners |

### How it stays safe

* Claude acts as the token's owner, with exactly the same permissions as on the
  website: it only sees games you created or were tagged in, and only the creator
  can finish a game. No tool deletes anything.
* Only a SHA-256 hash of the token is stored. **Turn off** on the profile page
  (or making a new token) stops the old token working straight away.
* Searching GolfCourseAPI and importing courses count against the same daily
  request limit as the website.

## Authors

Contributors names and contact info

Ray Bednara  (r_bednara@mail.fhsu.edu)


## AI Usage

Claude Code (Anthropic) was used throughout this project; details are added as
each part is built.
