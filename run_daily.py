"""Daily job: pick a trending AI concept -> write the lesson -> animate the long video + Short.

    python run_daily.py                       # today's lesson (writer picks the topic)
    python run_daily.py --topic "Quantization" # force a topic
    python run_daily.py --lesson examples/lesson_example.json   # render a saved/edited lesson
    python run_daily.py --day 2026-12-05      # build for another date

Then `python publish.py` uploads both. Output: output/YYYY-MM-DD/{lesson.json, video.mp4,
short.mp4, thumbnail.jpg, post.json}.
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

import config  # noqa: E402


def load_env():
    env = config.ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def arg(name, default=""):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def _stamp(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _hashtags(tags: list[str], n=3) -> str:
    out = []
    for t in tags:
        h = re.sub(r"[^A-Za-z0-9]", "", t.title())
        if 2 < len(h) <= 30 and h not in out:
            out.append(h)
    return " ".join("#" + h for h in out[:n])


def _tags(lesson) -> list[str]:
    tags, total = [], 0
    for t in lesson.tags + [lesson.topic, "AI explained", "artificial intelligence", "machine learning", "AI for beginners"]:
        t = t.replace("#", "").replace(",", " ").strip()[:60]
        if t and t.lower() not in [x.lower() for x in tags] and total + len(t) + 3 < 480:
            tags.append(t)
            total += len(t) + 3
    return tags


def describe_long(lesson, chapters) -> str:
    chap = "\n".join(f"{_stamp(t if i else 0)} {name}" for i, (t, name) in enumerate(chapters))
    sub = f"\n\nSubscribe for one AI concept explained every day: https://www.youtube.com/{config.CHANNEL_HANDLE}" if config.CHANNEL_HANDLE else \
        "\n\nSubscribe for one AI concept explained every day."
    text = (f"{lesson.description}\n\nChapters\n{chap}{sub}\n\n"
            f"Narration uses a synthetic (AI) voice; the script and animations are produced for {config.CHANNEL_NAME}.\n\n"
            f"{_hashtags(lesson.tags)}")
    return text[:4900]


def describe_short(lesson) -> str:
    return (f"{lesson.description.split('. ')[0].rstrip('.')}.\n\nFull explainer: {{EPISODE_URL}}\n\n"
            f"Follow for one AI concept a day.\n\n#Shorts {_hashtags(lesson.tags, 2)}")[:4900]


def main():
    load_env()
    import topics
    import writer
    from build import build_all

    today = date.fromisoformat(arg("--day")) if "--day" in sys.argv else date.today()
    day_dir = config.OUTPUT_DIR / today.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    saved = config.SCRIPTS_DIR / f"{today.isoformat()}.json"

    if "--lesson" in sys.argv:
        src = Path(arg("--lesson"))
        print(f"1-2/4 Using lesson {src}")
        lesson = writer.Lesson.model_validate_json(src.read_text())
    elif saved.exists():  # an earlier attempt today already wrote it: reuse, so a retry never re-picks
        print(f"1-2/4 Reusing today's saved lesson {saved}")
        lesson = writer.Lesson.model_validate_json(saved.read_text())
    else:
        print("1/4 What's trending in AI")
        heads = topics.trending()
        done = topics.covered(today)
        print(f"  {len(heads)} recent headlines, {len(done)} concepts covered in the last {config.REPEAT_DAYS} days")
        (day_dir / "headlines.json").write_text(json.dumps(heads, indent=1, ensure_ascii=False))
        print("2/4 Writing the lesson")
        lesson = writer.write_lesson(heads, done, topics.unused_bank(done), today, arg("--topic"))
        if "--no-save" not in sys.argv:
            saved.write_text(lesson.model_dump_json(indent=1))
    lw, sw = writer.words(writer.long_scenes(lesson)), writer.words(lesson.short_scenes)
    print(f"  topic: {lesson.topic}  ({lw} + {sw} words)")
    if lesson.news_hook:
        print(f"  why now: {lesson.news_hook}")
    (day_dir / "lesson.json").write_text(lesson.model_dump_json(indent=1))

    print("3/4 Voicing and animating")
    out = build_all(lesson, day_dir, today)
    print(f"  video: {out['video']} ({out['long_seconds'] / 60:.1f} min)\n  short: {out['short']} ({out['short_seconds']:.0f}s)")

    short_title = lesson.short_title if "#shorts" in lesson.short_title.lower() else lesson.short_title + " #Shorts"
    post = {
        "status": "ready",
        "topic": lesson.topic,
        "episode": {"file": "video.mp4", "thumbnail": "thumbnail.jpg", "title": lesson.youtube_title[:100],
                    "description": describe_long(lesson, out["chapters"]), "tags": _tags(lesson),
                    "minutes": round(out["long_seconds"] / 60, 1)},
        "short": {"file": "short.mp4", "title": short_title[:100], "description": describe_short(lesson),
                  "tags": _tags(lesson), "seconds": round(out["short_seconds"])},
    }
    (day_dir / "post.json").write_text(json.dumps(post, indent=1, ensure_ascii=False))
    print(f"4/4 Ready: {day_dir / 'post.json'}\n  title: {post['episode']['title']}\n  short: {short_title}")


if __name__ == "__main__":
    main()
