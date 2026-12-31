import argparse
import re
from config import OURA_TOKEN, ICAL_OUTPUT_PATH, DAYS_BACK, CUSTOM_TAG_NAMES
try:
    from config import MONTHLY_SUMMARY
except ImportError:
    MONTHLY_SUMMARY = True
try:
    from config import YEARLY_SUMMARY
except ImportError:
    YEARLY_SUMMARY = True
from oura_api.client import fetch_tag_data
from ical.generator import (
    generate_tags_calendar,
    save_calendar,
    load_existing_calendar,
    add_tag_summaries,
    prune_deleted_events,
)

_UUID_PATTERN = re.compile(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    re.IGNORECASE
)

def discover_custom_tags(tag_data: list):
    """Print a ready-to-paste CUSTOM_TAG_NAMES dict for all custom (UUID) tags found."""
    seen = {}
    last_occurrence = {}
    for tag in tag_data:
        code = tag.get("tag_type_code", "")
        if _UUID_PATTERN.match(code):
            if code not in seen:
                name = tag.get("custom_name") or f"Custom Tag ({code[:8]})"
                seen[code] = name
            ts = tag.get("start_time") or tag.get("start_day") or ""
            if ts > last_occurrence.get(code, ""):
                last_occurrence[code] = ts

    if not seen:
        print("No custom tags found in the fetched data.")
        print(f"Tip: try increasing DAYS_BACK in config.py to search further back.")
        return

    print(f"\nFound {len(seen)} custom tag(s). Add this to your config.py:\n")
    print("CUSTOM_TAG_NAMES = {")
    for uuid, name in seen.items():
        already_mapped = uuid in CUSTOM_TAG_NAMES
        if already_mapped:
            label = CUSTOM_TAG_NAMES[uuid]
            comment = "  # already in config"
        else:
            label = f"🏷️ {name}"
            last_ts = last_occurrence.get(uuid, "")
            comment = f"  # last seen: {last_ts}" if last_ts else ""
        print(f'    "{uuid}": "{label}",{comment}')
    print("}")

def main():
    parser = argparse.ArgumentParser(description="Sync Oura tags to iCalendar")
    parser.add_argument(
        "--discover",
        action="store_true",
        help="Print a ready-to-paste CUSTOM_TAG_NAMES dict for all custom tags found"
    )
    parser.add_argument(
        "--no-prune",
        action="store_true",
        help="Keep calendar events whose tags were deleted in the Oura app (default: remove them)"
    )
    args = parser.parse_args()

    print(f"Fetching enhanced tag data for the past {DAYS_BACK} days...")
    tag_data, window_start, window_end = fetch_tag_data(OURA_TOKEN, days_back=DAYS_BACK)

    if args.discover:
        if not tag_data:
            print("No tag data found.")
            return
        discover_custom_tags(tag_data)
        return

    # An empty fetch still proceeds: it means every tag in the window was
    # deleted, so their events must be pruned and the summaries refreshed.
    if not tag_data:
        print("No tag data found in the fetched window.")

    print("Loading existing calendar...")
    existing_calendar, existing_uids, existing_events = load_existing_calendar(ICAL_OUTPUT_PATH)

    print(f"Generating calendar with {len(tag_data)} new tag entries...")
    calendar = generate_tags_calendar(
        tag_data,
        existing_calendar,
        existing_uids,
        custom_tag_names=CUSTOM_TAG_NAMES,
        existing_events=existing_events
    )

    if args.no_prune:
        print("Skipping prune of deleted tags (--no-prune).")
    else:
        print("Pruning events for tags deleted in the app...")
        calendar = prune_deleted_events(calendar, tag_data, window_start, window_end)

    print("Refreshing monthly and yearly tag summaries...")
    calendar = add_tag_summaries(calendar, CUSTOM_TAG_NAMES, monthly=MONTHLY_SUMMARY, yearly=YEARLY_SUMMARY)

    print(f"Saving calendar to {ICAL_OUTPUT_PATH}...")
    if not save_calendar(calendar, ICAL_OUTPUT_PATH):
        raise SystemExit(1)

    print("Done.")

if __name__ == "__main__":
    main()
