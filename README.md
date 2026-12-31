# Oura Tags iCal

Generate a tag calendar from your Oura Ring [Enhanced Tags](https://support.ouraring.com/hc/en-us/articles/360038676993-How-to-Use-Tags) as an `.ics` file you can import into calendar apps like Google Calendar, Apple Calendar, or Outlook.

## Features

- Fetches enhanced tag data from the Oura API v2
- Converts tags into iCalendar format (`.ics`)
- Preserves existing data: Automatically merges new data with existing calendar entries, preventing data loss
- Auto-updates changed events: If a tag's name or comment was edited in the Oura app, the calendar event is overwritten on next sync
- Monthly and yearly summaries: Adds an all-day summary event on the last day of each month and each year listing how many of each tag were logged in that period
- Duplicate prevention: Skips events that already exist and haven't changed
- Supports pagination for large tag datasets
- Emoji-labeled tags for quick recognition:
  - ☕ Caffeine, 🍷 Alcohol, 🍽️ Late Meal, 😰 Stressful Day
  - 🏋️ Workout, 🌳 Outdoor Time, 🧘 Meditation, 😴 Nap
  - 📱 Screen Time, 🤒 Sick, 🧖 Sauna, 🥶 Cold Exposure
  - 🍺 Beer, 🍷 Wine, ☕ Coffee, ✈️ Airplane
  - 💊 Supplement, 💧 Hydration, 📓 Journal, and more
- Configurable custom tag names with custom icons via `CUSTOM_TAG_NAMES`
- `--discover` mode to auto-detect custom tag UUIDs and print a ready-to-paste `CUSTOM_TAG_NAMES` config block
- Includes tag comments in event descriptions
- Handles timed events, start-only events, and all-day events
- Keeps the calendar in sync with the app: tags deleted (or edited) in Oura are removed from the calendar within the fetched `DAYS_BACK` window (disable with `--no-prune`)
- Compatible with major calendar clients

## Requirements

- Python 3.8+
- Oura API token with `tag` scope
- Dependencies:
  - `icalendar`
  - `requests`

## Setup

1. Clone the repo:
   ```bash
   git clone https://github.com/ramhee98/oura-tags-ical.git
   cd oura-tags-ical
   ```

2. Create a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Create `config.py` or copy `config.py.template` and modify it with:
   ```bash
   cp config.py.template config.py
   ```

## Configuration

Edit `config.py` with your settings:

```python
# Your Oura API personal access token (requires 'tag' scope)
OURA_TOKEN = "your-token-here"

# Path where the generated iCalendar (.ics) file will be saved
ICAL_OUTPUT_PATH = "./tags.ics"

# Number of past days to fetch tag data for
DAYS_BACK = 7

# Add an all-day "Tag Summary" event on the last day of each month
MONTHLY_SUMMARY = True

# Add an all-day "Yearly Tag Summary" event on December 31 of each year
YEARLY_SUMMARY = True

# Map custom tag UUIDs to human-readable names (include your own emoji/icon)
# Find your tag UUIDs by running: python3 main.py (check the Description field in generated events)
CUSTOM_TAG_NAMES = {
    "d96e0d94-8f35-4708-a2a6-c575164824cc": "🍵 Matcha Latte",
}
```

## Usage

### Sync tags to calendar

```bash
python3 main.py
```

This will:
1. Load any existing calendar data from your `tags.ics` file
2. Fetch new enhanced tag data from the Oura API for the specified number of days
3. Add new events and overwrite any events whose name or comment changed
4. Refresh the monthly and yearly summary events
5. Save the updated calendar to `tags.ics`

**Note**: The script automatically preserves your existing tag data, so you can run it regularly to update your calendar with new entries without losing historical data. If a tag was renamed in the Oura app, the old calendar event will be replaced automatically.

### Monthly and yearly summaries

On every sync, the script adds (and keeps up to date) an **all-day summary event on the last day of each month** that contains tags. The event lists how many of each tag were logged that month, so you get an at-a-glance overview directly in your calendar app:

**Title:**
```
📊 Tag Summary, June 2026
```

**Description:**
```
Tags: 15
6x ☕️ Flat White
4x ☕️ Cappuccino
2x 🍺 Beer
1x 🍵 Matcha Latte
1x 🍷 Wine
1x 🧊☕️ Iced Coffee
```

A matching **yearly summary** (e.g. `🏆 Yearly Tag Summary, 2026`) is added on December 31 of each year that contains tags. It counts only tags present in your calendar file, so a year you synced only partly shows a partial total.

Summaries are derived from your real tag events, so they are recomputed on every run and never counted as tags themselves. The current month's and year's summaries update as you keep logging tags, and unchanged summaries are left untouched to avoid spurious updates in calendar clients. Set `MONTHLY_SUMMARY = False` or `YEARLY_SUMMARY = False` to remove them.

Tag names follow your current `CUSTOM_TAG_NAMES`, also for past months. Events written by older versions lack the tag code this relies on and are counted by their title; run once with a larger `DAYS_BACK` to update them.

### Discover custom tag UUIDs

```bash
python3 main.py --discover
```

Prints a ready-to-paste `CUSTOM_TAG_NAMES` dict for all custom (UUID-based) tags found in the last `DAYS_BACK` days. Tags already mapped in `config.py` are shown with their current label. Unknown tags show their last occurrence timestamp to help you identify what they are:

```
Found 2 custom tag(s). Add this to your config.py:

CUSTOM_TAG_NAMES = {
    "d96e0d94-8f35-4708-a2a6-c575164824cc": "☕️ Cappuccino",  # already in config
    "2d0c32d5-bf74-46e4-b7e6-cb2a62328a0e": "🏷️ Custom Tag (2d0c32d5)",  # last seen: 2026-02-06T06:47:20+01:00
}
```

Increase `DAYS_BACK` in `config.py` if you expect older custom tags to appear.

### Pruning deleted tags

By default, each run removes calendar events whose tag no longer exists in Oura — for example, a tag you deleted or edited in the app. Pruning is scoped to the fetched window: only events whose start date falls within the last `DAYS_BACK` days are eligible, so older events are never touched (the fetch carries no information about them). Summary events are regenerated separately and are never pruned.

To keep stale events instead, run with `--no-prune`:

```bash
python3 main.py --no-prune
```

Pruning also runs when a fetch returns no tags at all, so deleting the only tag(s) in the window removes their events too.

## Example Calendar Output


**Title:**
```
☕ Caffeine
```

**Description:**
```
(no description, unless a comment is present)
```

**Title (custom tag with configured name):**
```
🍵 Matcha Latte
```

**Description (if a comment exists):**
```
Before bed
```

## Related

- [oura-sleep-ical](https://github.com/ramhee98/oura-sleep-ical) — Generate a sleep calendar from Oura Ring data