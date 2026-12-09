### INF601 - Advanced Programming in Python
### Ray Bednara
### Final Project


# Golf Buddies

A Django web app for playing golf games with your friends. It picks the course,
keeps score hole by hole on your phone, works out the winners of several game
formats at once using everyone's handicap, and tracks your progress over time.
Course data comes from [GolfCourseAPI](https://golfcourseapi.com), and an MCP
server lets Claude search courses, set up games, enter scores and report winners.

## Description

Golf Buddies is a course picker and score keeper for a group of friends, so
nobody has to decide where to play every time. Import courses from
GolfCourseAPI, mark your favorites, and let the app pick one. Then set up a
game, tag your friends (or add them as guests), choose one or more formats, and
enter scores as you play. Leaderboards update live, finished rounds feed a stats
page, and the same features are available to Claude through MCP tools.

**Features**

*Courses*
* Search GolfCourseAPI and import a course with all of its tees and the full
  scorecard (par, yards and stroke index for every hole)
* Searches are cached for 7 days and imported courses are stored locally. A
  daily request counter stops the app at your plan's limit (35 a day on the
  free tier), with a clear message instead of an error
* Favorite courses, and **Pick a course for us**: a random pick from your
  favorites that can skip anywhere you've played in the last 14 days

*Games*
* Players are either registered users, tagged by `@username`, or guests added
  by name. Tagged users see the game under **My games**
* Handicaps follow the World Handicap System: each user's handicap index is on
  their profile (a guest's is typed in), and the course handicap comes from the
  tee's slope and rating, using 9-hole ratings for 9-hole rounds. Strokes fall
  on holes by stroke index, and plus handicaps give strokes back
* Play 18 holes, the front 9 or the back 9, with as many formats as you like,
  all scored from the same card:

| Format | Line-up | How it works |
|--------|---------|--------------|
| Stroke play | 1+ players | Count every stroke; lowest total wins, gross or net |
| Stableford | 1+ players | Points per hole: par 2, birdie 3, bogey 1, worse 0 |
| Skins | 2+ players | Lowest score on a hole, alone, wins the skin; ties carry over |
| Match play | 1 v 1 or 2 v 2 | Win holes, not strokes (2 v 2 is better ball) |
| Nassau | 1 v 1 or 2 v 2 | Three matches in one: front 9, back 9 and the full 18 |
| Best ball | teams of 2 | The better score of each team counts on every hole |
| Scramble | teams of 2–4 | One team score per hole, with WHS team handicap allowances |
| Wolf | 4 players | The Wolf rotates, picks a partner or goes it alone for more points |
| Vegas | 2 teams of 2 | Team scores pair up (a 4 and a 5 make 45); a birdie flips the other team's number |
| Bingo Bango Bongo | 2+ players | A point each for first on the green, closest to the pin, first in the hole |

* Formats have options, such as net or gross, handicap allowance, carryovers,
  Wolf bonus points and the Vegas birdie flip
* Hole-by-hole score entry built for phones: +/− steppers, scores start at par,
  dots for handicap strokes, and buttons for per-hole calls (the Wolf's partner,
  Bingo Bango Bongo points). A full scorecard grid is there for catching up
* Live leaderboards that refresh every 30 seconds during a game, with a
  hole-by-hole account of how each format was decided
* Everyone in a game can keep score. Only the person who set it up can edit
  it, finish or reopen it, or delete it. Anyone else can't see it at all

*Your golf*
* **Stats**: rounds played, average and best scores (18 and 9 holes), a
  birdie/par/bogey breakdown, average score by par, a recent trend and wins by
  format
* **Guests**: when a friend you played with as a guest signs up, link their
  guest name to their new account and every past game becomes theirs too

*Claude (MCP)*
* An MCP server with 17 tools that does all of the above from a conversation
  with Claude, using a personal token from your profile page (see below)

*Admin*
* The Django admin covers users and profiles, courses and tees, games, scores
  and per-hole calls, plus the API cache and daily request counter

**Project structure**
* `golfbuddies/` &mdash; project settings (read from `.env`) and root URLconf
* `accounts/` &mdash; registration, login, profiles and MCP tokens
* `courses/` &mdash; course models, the GolfCourseAPI client with its cache and
  daily limit, and the course pages
* `games/` &mdash; games, players, teams, scores, stats and guest linking
  * `services.py` &mdash; the business logic, shared by the web views and the MCP
    server so both behave the same way
  * `handicap.py` &mdash; the WHS handicap math
  * `formats/` &mdash; one scoring engine per format. Engines are plain Python
    with no database access, so they are easy to test and a new format is one
    new module
* `golfmcp/` &mdash; the FastMCP server, its tools and the `run_mcp` command
* `templates/`, `static/` &mdash; Bootstrap 5 templates and small CSS/JS additions

## Getting Started

### Dependencies

* Python 3.13
* pip install all items found in requirements.txt (Django 6.1, `mcp[cli]`,
  `httpx`, `python-dotenv`)
* A GolfCourseAPI key from https://golfcourseapi.com (the free tier is enough)
* Claude Code, only if you want to use the MCP server

### Installing

* Clone or download this repository
* From the project root, create and activate a virtual environment:
```
python -m venv .venv
.venv\Scripts\activate
```
  (on macOS/Linux: `source .venv/bin/activate`)
* Install dependencies:
```
pip install -r requirements.txt
```

### Configuration

Settings are read from environment variables, or from a `.env` file in the
project root. `.env` is gitignored, so secrets are never committed.

* Copy `.env.example` to `.env`
* `DJANGO_SECRET_KEY` &mdash; required; the site won't start without it. The
  example file shows a one-line command that generates one
* `DJANGO_DEBUG` &mdash; keep `True` for running locally (`runserver` only serves
  the CSS and JavaScript in debug mode)
* `DJANGO_ALLOWED_HOSTS` and `DJANGO_TIME_ZONE` &mdash; the defaults suit a local copy
* `GOLFCOURSE_API_KEY` &mdash; your GolfCourseAPI key. Without it the site still
  runs, but searching GolfCourseAPI and importing courses explain that no key is set
* `GOLFCOURSE_API_DAILY_LIMIT` &mdash; your plan's daily request limit (35 on the free tier)

### Database Initialization

Django uses SQLite, so there's no database server to install. The project reads
and writes a local `db.sqlite3` file, which is gitignored.

* Apply the migrations (already committed in each app's `migrations/` folder) to
  create the tables:
```
python manage.py migrate
```
* Create an admin account for http://127.0.0.1:8000/admin/:
```
python manage.py createsuperuser
```

### Executing program

```
python manage.py runserver
```
* Open a browser to http://127.0.0.1:8000/
* Register an account and set your handicap index under **Profile**
* Go to **Courses**, search for a course and import it, and mark it a favorite
* Choose **New game**: pick the course, tee and holes, add players and teams,
  and tick the formats to play
* Enter scores hole by hole, watch the leaderboards, and finish the game when
  the round is over; it then counts on your **Stats** page

### Running tests

```
python manage.py test
```
The 270 tests cover every scoring format against hand-worked scorecards, the
handicap math, the views and their permissions, stats, guest linking, the MCP
tools and tokens, and the GolfCourseAPI client. The client is tested against a
fake transport, so the tests make no network calls and use none of your daily
requests.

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
| `get_my_stats` | The same numbers as the Stats page |
| `link_guest` | Links a guest name in your games to a friend's new account |

### How it stays safe

* Claude acts as the token's owner, with exactly the same permissions as on the
  website: it only sees games you created or were tagged in, and only the creator
  can finish a game. No tool deletes anything.
* Only a SHA-256 hash of the token is stored. **Turn off** on the profile page
  (or making a new token) stops the old token working straight away.
* Searching GolfCourseAPI and importing courses count against the same daily
  request limit as the website.

### Acceptance test

The acceptance test is: **Claude, using only this server, finds a course, sets up
a game, enters scores and reports the winner.** With the server registered, run
it headlessly:
```
claude -p "Using only the golf-buddies tools: 1) say who I am, 2) find one of my saved courses and choose a tee, 3) create a stroke play and skins game for the front nine with me and a guest named Sam, 4) enter scores for the first three holes, 5) show the leaderboard and who is winning." --allowedTools "mcp__golf-buddies"
```
This prints a report of each step and the standings. The game it creates is a
real one: open it on the website to see the same scores and leaderboard, then
delete it from its **Manage** page if you don't want to keep it.

## Authors

Contributors names and contact info

Ray Bednara  (r_bednara@mail.fhsu.edu)


## AI Usage

Claude Code (Anthropic) was used throughout this project, working from the
final project outline:
* **Planning:** turned the outline into a written plan covering the data model,
  the shared service layer, the scoring-engine design and eight build phases,
  after reading GolfCourseAPI's OpenAPI spec and terms of use (which set the
  35-requests-a-day free tier and allow caching course data for internal use)
* **Code:** wrote the Django project and its apps, the GolfCourseAPI client with
  its cache and daily limit, the WHS handicap functions, the ten scoring engines,
  the Bootstrap templates and JavaScript, the stats page, guest linking, and the
  FastMCP server with its personal tokens
* **Tests:** wrote the automated tests, including a hand-worked scorecard for
  every format, and ran the full suite at the end of each phase. One live search
  and one course fetch (two requests) checked GolfCourseAPI's real responses
  against its spec; they matched, except that a single course comes back wrapped
  in a `course` object, which the client handles
* **Checking in a browser:** ran the development server and used Claude Code's
  built-in browser, signed in as a local test account, to walk through each new
  feature at phone width and fix the layout problems it found
* **MCP:** connected Claude Code to the server with a token for a local test
  account and ran a headless `claude -p` session that set up a game, entered
  scores and read back the winner, then confirmed the result in the database
* **This README**

Decisions made by the author:
* Players are tagged per game, with guests as placeholders, rather than a
  friends list
* Which game formats to support, and entering handicap indexes by hand
* A Golf Buddies MCP server that shares the app's database, rather than one that
  only wraps GolfCourseAPI
* Leaving out a "courses near me" search, because GolfCourseAPI's location
  search needs a paid plan

Claude Code stopped at the end of each build phase so the author could review
the work, and the author made every commit.
