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

# Don't explain the same concept again within this many days.
REPEAT_DAYS = 90

# Each weekday gets its own accent colour, so the channel doesn't look like one template repeated.
THEMES = [
    (0, 214, 255),     # Mon cyan
    (124, 92, 255),    # Tue violet
    (0, 230, 150),     # Wed mint
    (255, 166, 0),     # Thu amber
    (255, 77, 141),    # Fri pink
    (64, 156, 255),    # Sat blue
    (190, 242, 60),    # Sun lime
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
