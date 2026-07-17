"""Read-only probe: dump a day's diary to reveal the exercise-entry schema.

Used to design an `add_exercise` client method: we need to see how Cronometer
represents an exercise diary entry (the `type` value, the exercise-id field,
the duration field, and how calories are stored) before we can POST one.

This ONLY reads. It calls client.get_diary(day) and prints the entries.
Nothing is written to or deleted from your diary.

Usage:
    uv run python scripts/dump_diary.py 2026-07-15
    uv run python scripts/dump_diary.py            # defaults to today

Credentials come from CRONOMETER_USERNAME / CRONOMETER_PASSWORD, loaded from a
.env in the repo (if present) or the environment.
"""

import json
import sys
from datetime import date

from dotenv import find_dotenv, load_dotenv

from cronometer_api_mcp.client import CronometerClient


def parse_day(args: list[str]) -> date | None:
    if not args:
        return None
    try:
        y, m, d = (int(part) for part in args[0].split("-"))
        return date(y, m, d)
    except ValueError:
        sys.exit(f"Could not parse date {args[0]!r}; expected YYYY-MM-DD")


def main() -> None:
    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path, override=False)

    day = parse_day(sys.argv[1:])
    client = CronometerClient()
    data = client.get_diary(day)
    entries = data.get("diary", [])

    # Group entries by their `type` so the exercise shape is easy to spot.
    by_type: dict[str, list[dict]] = {}
    for entry in entries:
        by_type.setdefault(str(entry.get("type")), []).append(entry)

    print(f"\nDiary for {client._format_day(day)}: {len(entries)} entries")
    print("Entry types present:", {t: len(v) for t, v in by_type.items()})

    # Print the full JSON of every non-food entry (exercise, activity, etc.).
    # Foods ("Serving") are already understood, so skip them to reduce noise.
    for entry_type, group in by_type.items():
        if entry_type == "Serving":
            continue
        print(f"\n===== type={entry_type} ({len(group)}) =====")
        for entry in group:
            print(json.dumps(entry, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
