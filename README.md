# AI Decoded Daily: an automated, faceless AI-explainer channel

Every day, GitHub Actions makes and uploads **one animated explainer (about 7–9 minutes, 16:9)** and **one Short (40–50 seconds, 9:16)** about a single AI concept, such as RAG, tokens, embeddings, Mixture of Experts or agents. Nothing runs on your Mac.

## How a day is made

1. **Pick a trending concept** (`topics.py`). It reads the last 3 days of AI headlines from Hacker News, Hugging Face, The Decoder, TechCrunch, The Verge, OpenAI, Google and others. The writer then picks the concept those headlines make most timely. For example, a new model launch might make "context windows" the topic of the day. It never repeats a concept the channel has already covered, and if the news points to nothing teachable, it falls back to a bank of about 80 evergreen concepts.
2. **Write the lesson** (`writer.py`). Free Gemini writes it, or Claude if `ANTHROPIC_API_KEY` is set. The structure is: a hook, then what the concept is (a definition and an analogy), how it works step by step, a worked example, its strengths and limits, and a recap. The lesson is split into scenes. Each scene is 1–3 spoken sentences plus a diagram, given as data (a type and its labels). Each day also follows the next of 7 lesson formats (classic explainer, myth vs fact, build it from scratch, story of the idea, explain like I'm five then level up, real-world walkthrough, head to head). The writer is shown the channel's recent titles and opening hooks and told not to reuse them. Any lesson that comes back too short, or with a diagram that doesn't fit its type, is sent back to be fixed.
3. **Animate** (`anim.py`). There are 12 animated diagram types: `title`, `definition` (typewriter), `bullets`, `flow` (a pipeline with a data packet travelling along it), `cycle` (a loop), `compare` (A vs B), `network` (a neural net with activations flowing through), `tokens` (a sentence splitting into token chips with IDs), `vectors` (an embedding space with a similarity search), `bars`, `chat` (with typing dots) and `stat` (a number counting up). **Each element appears the moment the narrator says it**, using the voice's word timings. The backdrop drifts gently. Every day gets the next of 14 accent colours and the next of 4 backdrop patterns (dots, grid, waves, constellation), so the same look only comes back every 28 days. Every chapter gets a label and a progress bar.
4. **Voice and sound** (`audio.py`). The narration uses Microsoft's free neural voice through edge-tts, with Piper as a backup voice. The music bed is generated fresh each day and dips under the voice, with whooshes at chapter changes. Loudness is set to YouTube's −14 LUFS.
5. **Short.** It's vertical, uses the same diagrams laid out for a phone, has big word-by-word captions and a faster read.
6. **Thumbnail.** A big 2–4 word hook sits on the left and the lesson's best diagram on the right.
7. **Upload** (`publish.py`). Both videos are scheduled to go public at `POST_HOUR` (17:00 Irish time, which is noon in New York). The long video's description has a search-friendly opener, a "you'll learn" list, chapters, key terms, links to the channel's latest videos, a comment question and hashtags. The Short links to the long video. Both are marked as containing synthetic media.

## GitHub setup (one time)

The repo needs these secrets (**Settings → Secrets and variables → Actions**):

| Secret | What |
|---|---|
| `GEMINI_API_KEY` | Free key from aistudio.google.com. You can reuse the news channel's key. |
| `YOUTUBE_CLIENT_SECRET` | `secrets/client_secret.json` of **this channel's own** Google Cloud project (see below) |
| `YOUTUBE_TOKEN` | `secrets/token.json`, made by `python upload.py --login` while signed in as the **new channel** |
| `ANTHROPIC_API_KEY` | Optional. Claude writes the lessons instead of Gemini. |

**Why a new Google Cloud project:** YouTube's free API quota is about 6 uploads a day per project, and the news channel already uses all 6. So create a second project:

1. Create the new YouTube channel (a Brand Account works well). Verify it at youtube.com/verify, which unlocks custom thumbnails.
2. In console.cloud.google.com, create a new project and enable **YouTube Data API v3**.
3. Set up the OAuth consent screen (External) and **publish it to "In production"**. In Testing mode, the login expires every 7 days.
4. Create an OAuth client ID of type **Desktop app**, then save its JSON as `secrets/client_secret.json` in this folder.
5. Log in as the new channel and store both secrets:
   ```bash
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   .venv/bin/python upload.py --login
   ../tools/gh secret set YOUTUBE_CLIENT_SECRET < secrets/client_secret.json
   ../tools/gh secret set YOUTUBE_TOKEN < secrets/token.json
   ../tools/gh secret set GEMINI_API_KEY
   ```
6. Fill in the *YouTube API Services Audit* form for the new project. Until it's approved, YouTube keeps API uploads **Private**, and you make them public with one click in YouTube Studio.

## Running it

- **Automatic:** `.github/workflows/daily.yml` wakes every 30 minutes from 3 hours before posting time, builds the day's videos once and uploads them. If an attempt fails, the next wake-up retries, reusing the saved lesson, so nothing is uploaded twice.
- **Test without uploading:** go to Actions → **Test render** → Run workflow. `sample` renders the example RAG lesson; `write` writes a fresh lesson. Download the videos from the run's artifacts.
- **Force a topic:** go to Actions → **Daily AI explainer** → Run workflow and fill in `topic`.
- **Fix a lesson by hand:** edit `scripts/YYYY-MM-DD.json` before posting time. The run renders the saved lesson instead of writing a new one.
- **Locally:** `.venv/bin/python run_daily.py --lesson examples/lesson_example.json` renders the sample into `output/`.

## Settings (`config.py`)

`CHANNEL_NAME`, `CHANNEL_HANDLE`, `VOICE`, `POST_HOUR`, `THEMES` (the daily colours), `FORMATS` (the daily lesson styles), `TREND_FEEDS`, `REPEAT_DAYS`, and the word-count targets. To change the posting time, also adjust the cron hours in `daily.yml`, which are in UTC.

## Staying monetizable

YouTube demonetizes "mass-produced, repetitive" content. This channel's protection is real teaching value: original scripts, original animations, analogies and worked examples. For the first few weeks, skim each day's `scripts/YYYY-MM-DD.json` and tweak anything off. Keep the synthetic-media disclosure turned on.
