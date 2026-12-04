"""Upload a built day: the long video (with thumbnail) and the Short.

    python publish.py                        # today's build, both public at POST_HOUR (Irish time), or now if past
    python publish.py 2026-12-05 --now       # a specific day, public right away
    python publish.py --private              # upload as Private for review in YouTube Studio
    python publish.py --state scripts/state/2026-12-05.json   # remembers what's uploaded, so retries never duplicate
"""
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

import config  # noqa: E402


def at_hour(day: date, hour: int) -> str | None:
    """UTC RFC 3339 time for hour:00 (POST_TZ) on `day`, or None if under 5 minutes away / past."""
    when = datetime.combine(day, time(hour, 0), ZoneInfo(config.POST_TZ)).astimezone(timezone.utc)
    if when < datetime.now(timezone.utc) + timedelta(minutes=5):
        return None
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.endswith(".json")]
    day = date.fromisoformat(args[0]) if args else date.today()
    folder = config.OUTPUT_DIR / day.isoformat()
    path = folder / "post.json"
    if not path.exists():
        raise SystemExit(f"Nothing built for {day} ({path} missing). Run run_daily.py first.")
    post = json.loads(path.read_text())
    private = "--private" in sys.argv
    when = None if ("--now" in sys.argv or private) else at_hour(day, config.POST_HOUR)
    state_file = Path(sys.argv[sys.argv.index("--state") + 1]) if "--state" in sys.argv else folder / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}

    def save():
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state, indent=1))

    from upload import upload
    ep, sh = post["episode"], post["short"]
    label = "private, for review" if private else (f"public at {when}" if when else "public now")
    if not state.get("episode_url"):
        print(f"Uploading long video ({label}): {ep['title']}")
        state["episode_url"] = upload(folder / ep["file"], folder / ep["thumbnail"], ep["title"], ep["description"],
                                      ep["tags"], when, private)
        save()
    print(f"  {state['episode_url']}")
    if not state.get("short_url"):
        print(f"Uploading Short ({label}): {sh['title']}")
        state["short_url"] = upload(folder / sh["file"], None, sh["title"],
                                    sh["description"].replace("{EPISODE_URL}", state["episode_url"]), sh["tags"],
                                    when, private)
        save()
    print(f"  {state['short_url']}")
    post.update(status="uploaded", **state)
    path.write_text(json.dumps(post, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
