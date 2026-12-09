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
  2v2 best ball, scramble, Wolf
* Mobile-friendly hole-by-hole score entry and live leaderboards
* An MCP server (FastMCP, stdio) exposing the same features as tools for Claude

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

## Authors

Contributors names and contact info

Ray Bednara  (r_bednara@mail.fhsu.edu)


## AI Usage

Claude Code (Anthropic) was used throughout this project; details are added as
each part is built.
