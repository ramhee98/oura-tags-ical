from datetime import datetime, timezone, date, timedelta
from typing import List, Dict, Optional
from collections import Counter, defaultdict
from icalendar import Calendar, Event
import calendar as calendar_module
import hashlib
import os
import re

# UID prefix used for the auto-generated summary events: monthly ones end in
# YYYY-MM, yearly ones in YYYY.
# These are derived from the real tag events, so they are excluded from
# the summary counts and fully regenerated on every run.
SUMMARY_UID_PREFIX = "oura-tag-summary-"

# Map known tag_type_codes to human-readable names with emoji
TAG_LABELS = {
    "tag_generic_caffeine": "☕ Caffeine",
    "tag_generic_alcohol": "🍷 Alcohol",
    "tag_generic_late_meal": "🍽️ Late Meal",
    "tag_generic_stressful_day": "😰 Stressful Day",
    "tag_generic_workout": "🏋️ Workout",
    "tag_generic_outdoor_time": "🌳 Outdoor Time",
    "tag_generic_meditation": "🧘 Meditation",
    "tag_generic_nap": "😴 Nap",
    "tag_generic_screen_time": "📱 Screen Time",
    "tag_generic_sick": "🤒 Sick",
    "tag_generic_relaxation": "🛀 Relaxation",
    "tag_generic_reading": "📖 Reading",
    "tag_generic_sauna": "🧖 Sauna",
    "tag_generic_cold_exposure": "🥶 Cold Exposure",
    "tag_generic_breathwork": "🌬️ Breathwork",
    "tag_generic_journal": "📓 Journal",
    "tag_generic_supplement": "💊 Supplement",
    "tag_generic_hydration": "💧 Hydration",
    "tag_generic_early_meal": "🌅 Early Meal",
    "tag_generic_big_meal": "🍔 Big Meal",
    "tag_generic_light_meal": "🥗 Light Meal",
    "tag_generic_no_alcohol": "🚫🍷 No Alcohol",
    "tag_generic_no_caffeine": "🚫☕ No Caffeine",
    "tag_generic_airplane": "✈️ Airplane",
    "tag_generic_beer": "🍺 Beer",
    "tag_generic_coffee": "☕ Coffee",
    "tag_generic_wine": "🍷 Wine",
    "tag_sleep_alcohol": "🍷 Alcohol",
    "tag_sleep_sauna": "🧖 Sauna",
}

# Regex to detect UUID-style tag_type_codes (custom tags)
_UUID_PATTERN = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.IGNORECASE)

def _stable_uid_from_tag(tag: Dict) -> str:
    """Build a deterministic UID from tag content so re-runs deduplicate correctly."""
    parts = "|".join([
        tag.get("tag_type_code", ""),
        tag.get("start_time") or tag.get("start_day") or "",
        tag.get("end_time") or tag.get("end_day") or "",
        tag.get("comment") or "",
    ])
    digest = hashlib.sha1(parts.encode("utf-8")).hexdigest()
    return f"oura-tag-{digest}"

def _tag_uid(tag: Dict) -> str:
    """The UID an event for this tag carries. Mirrors generate_tags_calendar."""
    return tag.get("id") or _stable_uid_from_tag(tag)

def format_tag_label(tag: Dict, custom_tag_names: dict = None) -> str:
    """Convert a tag to a human-readable label."""
    tag_code = tag.get("tag_type_code", "")

    # Check known labels
    if tag_code in TAG_LABELS:
        return TAG_LABELS[tag_code]

    # Check user-configured custom tag names (value used as-is, include your own icon)
    if custom_tag_names and tag_code in custom_tag_names:
        return custom_tag_names[tag_code]

    # Use custom_name from API if available
    custom_name = tag.get("custom_name")
    if custom_name:
        return f"🏷️ {custom_name}"

    # For UUID-style codes, show as unknown custom tag
    if _UUID_PATTERN.match(tag_code):
        return f"🏷️ Custom Tag ({tag_code[:8]})"

    # Fall back to cleaning up the tag_type_code
    label = tag_code.replace("tag_generic_", "").replace("_", " ").title()
    return f"🏷️ {label}" if label else "🏷️ Tag"

def load_existing_calendar(path: str) -> tuple[Calendar, set[str], dict]:
    """
    Load an existing calendar file.
    Returns (calendar, set of UIDs, dict mapping uid -> VEVENT component).
    """
    if not os.path.exists(path):
        print(f"No existing calendar found at {path}. Starting fresh.")
        empty_cal = Calendar()
        empty_cal.add('prodid', '-//ramhee98//oura-tags-ical//EN')
        empty_cal.add('version', '2.0')
        empty_cal.add('x-wr-calname', 'Oura Tags')
        return empty_cal, set(), {}

    try:
        with open(path, 'rb') as f:
            existing_cal = Calendar.from_ical(f.read())

        existing_uids = set()
        existing_events = {}
        for component in existing_cal.walk():
            if component.name == "VEVENT":
                uid = component.get('uid')
                if uid:
                    uid_str = str(uid)
                    existing_uids.add(uid_str)
                    existing_events[uid_str] = component

        print(f"Loaded existing calendar with {len(existing_uids)} events.")
        return existing_cal, existing_uids, existing_events

    except Exception as e:
        print(f"Error loading existing calendar: {e}. Starting fresh.")
        empty_cal = Calendar()
        empty_cal.add('prodid', '-//ramhee98//oura-tags-ical//EN')
        empty_cal.add('version', '2.0')
        empty_cal.add('x-wr-calname', 'Oura Tags')
        return empty_cal, set(), {}

def generate_tags_calendar(tag_data: List[Dict], existing_calendar: Calendar, existing_uids: set[str], custom_tag_names: dict = None, existing_events: dict = None) -> Calendar:
    """Generate iCal events from Oura enhanced tag data."""
    cal = existing_calendar
    added = 0
    updated = 0
    skipped_existing = 0
    skipped_invalid = 0
    skipped_no_time = 0

    if existing_events is None:
        existing_events = {}

    for tag in tag_data:
        uid = _tag_uid(tag)
        tag_label = format_tag_label(tag, custom_tag_names)
        # The API returns "comment": null for tags without one; normalize to ""
        # so it compares equal to the empty description of an existing event.
        comment = tag.get("comment") or ""
        tag_code = tag.get("tag_type_code") or ""

        is_update = uid in existing_uids
        if is_update:
            existing = existing_events.get(uid)
            old_summary = str(existing.get('summary', '')) if existing else ''
            old_description = str(existing.get('description', '')) if existing else ''
            if old_summary == tag_label and old_description == comment:
                # Backfill the code on events written before X-OURA-TAG existed.
                if existing is not None and tag_code and existing.get('x-oura-tag') is None:
                    existing.add('x-oura-tag', tag_code)
                skipped_existing += 1
                continue

        # Determine start/end times
        start_time = tag.get("start_time")
        end_time = tag.get("end_time")
        start_day = tag.get("start_day")
        end_day = tag.get("end_day")

        event = Event()
        event.add('uid', uid)
        event.add('dtstamp', datetime.now(timezone.utc))
        event.add('created', datetime.now(timezone.utc))

        if start_time and end_time:
            # Timed event
            try:
                start = datetime.fromisoformat(start_time)
                end = datetime.fromisoformat(end_time)
            except Exception as e:
                print(f"Skipping tag due to invalid time: {e}")
                skipped_invalid += 1
                continue
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if end.tzinfo is None:
                end = end.replace(tzinfo=timezone.utc)
            event.add('dtstart', start)
            event.add('dtend', end)
        elif start_time:
            # Only start time, create a 0-minute event
            try:
                start = datetime.fromisoformat(start_time)
            except Exception as e:
                print(f"Skipping tag due to invalid time: {e}")
                skipped_invalid += 1
                continue
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            event.add('dtstart', start)
            event.add('dtend', start)
        elif start_day:
            # All-day event
            try:
                day = date.fromisoformat(start_day)
            except Exception as e:
                print(f"Skipping tag due to invalid date: {e}")
                skipped_invalid += 1
                continue
            event.add('dtstart', day)
            if end_day and end_day != start_day:
                event.add('dtend', date.fromisoformat(end_day))
        else:
            print(f"Skipping tag with no time information: {uid}")
            skipped_no_time += 1
            continue

        # Build description
        event.add('summary', tag_label)
        if tag_code:
            # Raw tag code, so summaries can count a tag across renames.
            event.add('x-oura-tag', tag_code)
        if comment:
            event.add('description', comment)

        if is_update:
            # Content changed — replace the old event only now that the new one
            # was built successfully, so an invalid update doesn't lose it.
            print(f"Updating changed event: {uid} ('{old_summary}' -> '{tag_label}')")
            cal.subcomponents = [c for c in cal.subcomponents if not (c.name == 'VEVENT' and str(c.get('uid', '')) == uid)]
            updated += 1
        else:
            added += 1
        cal.add_component(event)

    print(
        f"Summary: added {added}, updated {updated}, skipped {skipped_existing} existing, "
        f"{skipped_invalid} invalid, {skipped_no_time} without time info."
    )
    return cal

def _is_summary_event(component) -> bool:
    """True if a VEVENT is one of our generated monthly or yearly summary events."""
    return str(component.get('uid', '')).startswith(SUMMARY_UID_PREFIX)

def _event_start_date(component) -> Optional[date]:
    """
    Return a VEVENT's start as a plain date (the .date() of a timed event, or
    the date itself for an all-day event), or None if it has no usable start.

    A malformed/DURATION DTSTART yields something else (e.g. timedelta) and is
    treated like a missing start rather than crashing the whole run.
    """
    dtstart = component.get('dtstart')
    if dtstart is None:
        return None
    dt = getattr(dtstart, 'dt', None)
    # datetime is a subclass of date, so check it first to get the day portion.
    if isinstance(dt, datetime):
        return dt.date()
    if isinstance(dt, date):
        return dt
    return None

def _is_tag_event(component) -> bool:
    """
    True if a VEVENT was generated from an Oura tag, as opposed to a summary or
    an unrelated event in the same calendar. Events written before X-OURA-TAG
    existed are recognised by their UID (Oura's UUID or our content hash).
    """
    if component.name != "VEVENT" or _is_summary_event(component):
        return False
    if component.get('x-oura-tag') is not None:
        return True
    uid = str(component.get('uid', ''))
    return uid.startswith("oura-tag-") or _UUID_PATTERN.match(uid) is not None

def _current_labels(events: List, custom_tag_names: dict = None) -> Dict[str, str]:
    """
    Map each tag code in the given events to its current label: the configured
    or built-in one, otherwise the title of the code's most recent event (which
    carries the latest name set in the Oura app).
    """
    labels = {}
    for event in sorted(events, key=_event_start_date):
        code = str(event.get('x-oura-tag', ''))
        if not code:
            continue
        if code in TAG_LABELS or code in (custom_tag_names or {}):
            labels[code] = format_tag_label({"tag_type_code": code}, custom_tag_names)
        else:
            labels[code] = str(event.get('summary', '')).strip() or "🏷️ Tag"
    return labels

def _build_summary_event(uid: str, last_day: date, title: str, counter: Counter) -> Event:
    """Create an all-day summary event on the last day of a period."""
    lines = [f"Tags: {sum(counter.values())}"]
    # Most frequent first; ties broken alphabetically for stable output.
    lines.extend(
        f"{count}x {label}"
        for label, count in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    )

    event = Event()
    event.add('uid', uid)
    event.add('dtstart', last_day)  # date value -> all-day event
    event.add('dtend', last_day + timedelta(days=1))
    now_utc = datetime.now(timezone.utc)
    event.add('dtstamp', now_utc)
    event.add('created', now_utc)
    event.add('last-modified', now_utc)
    event.add('transp', 'TRANSPARENT')  # informational; don't mark as busy
    event.add('x-oura-summary', '1')
    event.add('summary', title)
    event.add('description', "\n".join(lines))
    return event

def add_tag_summaries(calendar: Calendar, custom_tag_names: dict = None, monthly: bool = True, yearly: bool = True) -> Calendar:
    """
    Insert/refresh an all-day summary event on the last day of each month
    and/or each year that contains tags, listing how many of each tag were
    added in that period.

    Tags are counted by their X-OURA-TAG code, so renaming a tag also renames
    it in past summaries. Older events without a code are counted by title.

    Previously generated summaries are always dropped (so none linger after a
    kind is disabled) and re-added when enabled. Summaries whose content is
    unchanged are preserved so calendar clients don't see spurious updates.
    """
    tag_events = [
        c for c in calendar.walk("VEVENT")
        if _is_tag_event(c) and _event_start_date(c) is not None
    ]
    labels = _current_labels(tag_events, custom_tag_names)

    months = defaultdict(Counter)  # (year, month) -> Counter(label -> count)
    years = defaultdict(Counter)  # year -> Counter(label -> count)
    for event in tag_events:
        day = _event_start_date(event)
        code = str(event.get('x-oura-tag', ''))
        label = labels.get(code) or str(event.get('summary', '')).strip() or "🏷️ Tag"
        months[(day.year, day.month)][label] += 1
        years[day.year][label] += 1

    events = []
    if monthly:
        for (year, month), counter in sorted(months.items()):
            last_day = date(year, month, calendar_module.monthrange(year, month)[1])
            events.append(_build_summary_event(
                f"{SUMMARY_UID_PREFIX}{year:04d}-{month:02d}", last_day,
                f"📊 Tag Summary, {last_day.strftime('%B %Y')}", counter,
            ))
    if yearly:
        for year, counter in sorted(years.items()):
            events.append(_build_summary_event(
                f"{SUMMARY_UID_PREFIX}{year:04d}", date(year, 12, 31),
                f"🏆 Yearly Tag Summary, {year}", counter,
            ))

    # Index existing summaries so we can preserve unchanged ones, then drop them
    # all; fresh or preserved ones are re-added below.
    existing_summaries = {
        str(c.get('uid')): c for c in calendar.walk("VEVENT") if _is_summary_event(c)
    }
    calendar.subcomponents = [
        c for c in calendar.subcomponents
        if not (c.name == "VEVENT" and _is_summary_event(c))
    ]

    created = 0
    preserved = 0
    for event in events:
        prev = existing_summaries.pop(str(event.get('uid')), None)
        if prev is not None and all(
            str(prev.get(key, '')) == str(event.get(key, '')) for key in ('summary', 'description')
        ):
            calendar.add_component(prev)
            preserved += 1
            continue
        # Preserve the original CREATED time when refreshing a summary.
        if prev is not None and prev.get('created') is not None:
            event.pop('created', None)
            event.add('created', prev.get('created').dt)
        calendar.add_component(event)
        created += 1

    print(
        f"Tag summaries: {len(months) if monthly else 0} month(s), {len(years) if yearly else 0} year(s) "
        f"({created} created/updated, {preserved} unchanged, {len(existing_summaries)} removed)."
    )
    return calendar

def prune_deleted_events(calendar: Calendar, tag_data: List[Dict], window_start: date, window_end: date) -> Calendar:
    """
    Remove tag events inside the fetched date window whose tag is no longer
    present in Oura (i.e. it was deleted, or its content — and therefore its
    content-derived UID — changed in the app).

    Only events whose start date falls within [window_start, window_end] are
    considered. Events outside the fetched window are left untouched because
    the fetch carries no information about them, and summary events are
    never pruned (add_tag_summaries regenerates those from scratch).
    """
    fetched_uids = {_tag_uid(tag) for tag in tag_data}

    kept = []
    removed = 0
    for component in calendar.subcomponents:
        if component.name != "VEVENT" or _is_summary_event(component):
            kept.append(component)
            continue

        start = _event_start_date(component)
        if start is None or not (window_start <= start <= window_end):
            # Outside the fetched window (or undatable) — we can't reason about
            # it from this fetch, so leave it alone.
            kept.append(component)
            continue

        uid = str(component.get('uid', ''))
        if uid in fetched_uids:
            kept.append(component)
            continue

        summary = str(component.get('summary', ''))
        print(f"Pruning event for tag deleted in app: {uid} ('{summary}')")
        removed += 1

    calendar.subcomponents = kept
    print(f"Pruned {removed} deleted-tag event(s) in window {window_start} to {window_end}.")
    return calendar

def save_calendar(calendar: Calendar, path: str) -> bool:
    """Write the calendar to disk. Returns True on success, False on I/O error."""
    try:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, 'wb') as f:
            f.write(calendar.to_ical())
        return True
    except OSError as e:
        print(f"❌ Failed to save calendar to '{path}': {e}")
        return False
