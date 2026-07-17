"""Sync Garmin activities into the Cronometer diary as exercise entries.

Replaces Cronometer's built-in Garmin exercise sync with a filtered one:
it logs your *discrete* activities (bike, run, workout) and never touches
Garmin's rolling "Daily Activity" resting-calorie aggregate. Turn Garmin's
exercise sync OFF in Cronometer before using this, or you'll double up.

Reads Garmin via the `garminconnect` library (cached OAuth tokens, no
password) and writes via this repo's CronometerClient.add_exercise.

------------------------------------------------------------------------
Pi setup (mirrors daily-foods.py):

  # add garminconnect to the existing cronometer venv
  ~/cronometer-mcp/bin/pip install garminconnect

  # run (Garmin tokens already cached at ~/.garminconnect from garmin-mcp)
  set -a; source ~/cronometer-mcp/cronometer.env; set +a
  ~/cronometer-mcp/bin/python garmin_to_cronometer.py            # today
  ~/cronometer-mcp/bin/python garmin_to_cronometer.py 2026-07-16 # a date
  ~/cronometer-mcp/bin/python garmin_to_cronometer.py --dry-run

Cron (e.g. hourly, so the current day fills in as you train):
  0 * * * * cd ~/cronometer-mcp && set -a && . ./cronometer.env && set +a \
            && ./bin/python garmin_to_cronometer.py >> garmin-sync.log 2>&1
------------------------------------------------------------------------

This is a sketch: verify calorie handling and dedup against your own data
before trusting it unattended. See the CALORIES and DEDUP notes below.
"""

import logging
import os
import sys
from datetime import date, datetime

from garminconnect import Garmin

from cronometer_api_mcp.client import CronometerClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("garmin-sync")

# Garmin token store written by garmin-mcp's auth CLI.
GARMIN_TOKENS = os.path.expanduser(os.getenv("GARMINTOKENS", "~/.garminconnect"))


def parse_args(argv: list[str]) -> tuple[date, bool]:
    dry_run = "--dry-run" in argv
    positional = [a for a in argv if not a.startswith("-")]
    if positional:
        y, m, d = (int(p) for p in positional[0].split("-"))
        return date(y, m, d), dry_run
    return date.today(), dry_run


def garmin_activities(day: date) -> list[dict]:
    """Discrete Garmin activities for a single day."""
    api = Garmin()
    api.login(GARMIN_TOKENS)  # resumes cached OAuth tokens; no password
    iso = day.isoformat()
    activities = api.get_activities_by_date(iso, iso)
    logger.info("Garmin returned %d activities for %s", len(activities), iso)
    return activities


def to_exercise(activity: dict) -> dict | None:
    """Map a Garmin activity to add_exercise kwargs. Returns None to skip."""
    minutes = round((activity.get("duration") or 0) / 60, 1)

    # CALORIES: log *active* calories = total - BMR. Garmin's `calories` is the
    # total burned during the activity (which includes the resting calories
    # Cronometer already counts for the whole day); `bmrCalories` is that
    # resting portion. Subtracting it matches what Cronometer's own Garmin
    # import stored (verified: 443 total - 69 bmr = 374 ~= Cronometer's 378.6).
    total = activity.get("calories") or 0
    bmr = activity.get("bmrCalories") or 0
    calories = total - bmr
    if calories <= 0 or minutes <= 0:
        return None  # strength sets etc. sometimes report no calories

    # Name: prefer Garmin's own label, fall back to the type key.
    name = activity.get("activityName") or (
        activity.get("activityType", {}).get("typeKey", "Exercise")
    )

    return {
        "name": name,
        "minutes": minutes,
        "calories": round(calories),
        "external_id": str(activity.get("activityId")),
    }


def already_logged(diary: list[dict], external_id: str) -> bool:
    """DEDUP: skip if an exercise with this Garmin activityId is already in the
    diary, so hourly re-runs don't double-log.

    We match on externalId -- the same key Cronometer's native Garmin import
    stores -- so this also avoids duplicating activities that native sync may
    have already imported during the transition off it.
    """
    return any(
        e.get("type") == "Exercise" and str(e.get("externalId")) == external_id
        for e in diary
    )


def main() -> None:
    day, dry_run = parse_args(sys.argv[1:])
    client = CronometerClient()
    existing = client.get_diary(day).get("diary", [])

    added = skipped = 0
    for activity in garmin_activities(day):
        ex = to_exercise(activity)
        if ex is None:
            continue
        if already_logged(existing, ex["external_id"]):
            logger.info("skip (already logged): %s (%.1f min)", ex["name"], ex["minutes"])
            skipped += 1
            continue
        start = activity.get("startTimeLocal", "")
        logger.info(
            "%s add: %s | %.1f min | %d kcal | %s",
            "DRY-RUN" if dry_run else "LOG",
            ex["name"], ex["minutes"], ex["calories"], start,
        )
        if not dry_run:
            client.add_exercise(day=day, source="Garmin", **ex)
            added += 1

    logger.info("Done %s: %d added, %d skipped", day.isoformat(), added, skipped)


if __name__ == "__main__":
    main()
