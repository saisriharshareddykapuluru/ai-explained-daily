"""All the knobs for the channel live here."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"          # one sub-folder per day
SECRETS_DIR = ROOT / "secrets"        # client_secret.json + token.json (never commit)
SCRIPTS_DIR = ROOT / "scripts"        # every lesson ever made (the no-repeat memory)

CHANNEL_NAME = "AI Decoded Daily"     # shown on screen, thumbnail and descriptions
CHANNEL_SPOKEN = "A.I. Decoded Daily" # how the voice says it
CHANNEL_HANDLE = ""                   # e.g. "@AIDecodedDaily" once the channel exists (used in descriptions)

# Script writer: Claude if ANTHROPIC_API_KEY is set, otherwise free Gemini (GEMINI_API_KEY).
CLAUDE_MODEL = "claude-opus-5-5"

# Lengths. edge-tts reads about 2.6 words/second at the episode rate.
EPISODE_MIN_WORDS = 1000              # about 7-8 minutes with the animation pauses
EPISODE_MAX_WORDS = 1500
SHORT_MIN_WORDS = 100                 # 40-50 seconds
SHORT_MAX_WORDS = 135

# Free Microsoft neural voice via edge-tts. `edge-tts --list-voices` lists others.
# A different voice from the news channel, so the two channels don't sound the same.
VOICE = "en-US-AvaMultilingualNeural"     # warm, sweet female voice
VOICE_RATE = "+0%"
SHORT_VOICE_RATE = "+12%"

# Posting: once a day, long video and Short both go public at this hour (Irish time).
# 17:00 Irish = 12:00 noon New York, when US viewers (the highest-paying audience) are on lunch.
POST_HOUR = 17
POST_TZ = "Europe/Dublin"
UPLOAD_PRIVACY = "public"
YOUTUBE_CATEGORY_ID = "27"            # Education
MADE_FOR_KIDS = False

# Never explain the same concept twice (checked against every lesson ever made).
REPEAT_DAYS = 3650

# Look: every day gets the next accent colour (14 of them) and the next backdrop pattern (4 of them),
# so no two days in a row look alike and the exact same look only comes back every 28 days.
THEMES = [
    (0, 214, 255),     # cyan
    (124, 92, 255),    # violet
    (0, 230, 150),     # mint
    (255, 166, 0),     # amber
    (255, 77, 141),    # pink
    (64, 156, 255),    # blue
    (190, 242, 60),    # lime
    (255, 110, 64),    # coral
    (0, 200, 200),     # teal
    (200, 120, 255),   # lavender
    (255, 210, 60),    # gold
    (90, 220, 255),    # sky
    (255, 92, 92),     # red
    (120, 255, 200),   # aqua
]

# Each day's lesson also uses the next format, so the videos don't follow one template.
FORMATS = [
    "Classic explainer: hook, what it is, how it works step by step, worked example, limits, recap.",
    "Myth vs fact: open with 3 common misconceptions about the concept, then bust each one while explaining how it really works.",
    "Build it from scratch: start from the simplest possible version and add one piece at a time until you reach the real thing.",
    "Story of the idea: the problem people had, the earlier attempts that failed, the breakthrough, and how it's used today.",
    "Explain it like I'm five, then level up: a very simple analogy first, then the same idea for a student, then for a developer.",
    "Real-world walkthrough: follow one concrete request through a real product step by step, explaining the concept at each stop.",
    "Head to head: compare the concept with the alternative people usually confuse it with, then show when to use which.",
]
# Where "what's trending in AI today" comes from. The writer picks a concept connected to these.
TREND_FEEDS = {
    "Hacker News": "https://hnrss.org/newest?q=AI+OR+LLM+OR+OpenAI+OR+Anthropic+OR+Gemini+OR+model&points=80",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "The Decoder": "https://the-decoder.com/feed/",
    "TechCrunch AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "The Verge AI": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "MarkTechPost": "https://www.marktechpost.com/feed/",
    "Google AI": "https://blog.google/technology/ai/rss/",
    "OpenAI": "https://openai.com/news/rss.xml",
}
TREND_HOURS = 72
