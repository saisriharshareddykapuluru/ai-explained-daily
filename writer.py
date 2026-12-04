"""Write the day's lesson: pick a trending AI concept and script a long explainer + a Short.

Every scene is 1-3 spoken sentences plus an animated graphic (a pipeline diagram, a neural
network, a token splitter, an embedding space...) described as data. anim.py draws them, so the
writer never has to produce pictures, only say what the diagram shows.
"""
import json
import os
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

import config

VisualType = Literal["title", "definition", "bullets", "flow", "cycle", "compare", "network",
                     "tokens", "vectors", "bars", "chat", "stat"]

VISUAL_GUIDE = """Visual types (pick the one that SHOWS what the narration says; vary them, never the same type 3 times in a row):
- title: big = a short title (max 6 words), sub = a tagline. Only for the very first scene and chapter openers.
- definition: big = the term, sub = a plain-English definition (max 22 words).
- bullets: items = 2-5 short points (max 6 words each). heading = what the list is.
- flow: items = 3-6 steps of a process in order (max 3 words each), e.g. ["Question","Embed","Search docs","Add context","LLM answers"]. heading = the process name.
- cycle: items = 3-5 steps of a repeating loop (max 3 words each), e.g. an agent's ["Think","Act","Observe"].
- compare: heading = what's compared; big = left title, sub = right title; items = left points, items2 = right points (2-4 each, max 5 words each).
- network: a neural network. items = layer labels (2-5, e.g. ["Input","Hidden","Hidden","Output"]); values = neurons per layer (2-7 each, same count as items).
- tokens: big = a short example sentence (max 10 words); items = how it splits into tokens, in order (4-12 pieces, sub-words allowed, e.g. ["Un","believ","able"]).
- vectors: an embedding space. big = the query word or phrase; items = 5-9 labels; the FIRST THREE items must be the closest in meaning to the query, the rest unrelated.
- bars: items = 2-6 labels; values = numbers (same count, e.g. probabilities or scores); sub = unit (e.g. "%" or "probability"); heading = what's measured. Only real, well-known numbers, or clearly illustrative ones (say so in the narration).
- chat: items = 2-4 chat messages alternating user then AI (max 18 words each).
- stat: big = one number with its unit (e.g. "175B", "1M", "90%"); sub = what it means (max 10 words). Only well-established facts."""


class Visual(BaseModel):
    type: VisualType
    heading: str = Field(default="", description="small heading above the graphic (max 6 words), optional")
    big: str = ""
    sub: str = ""
    items: list[str] = Field(default_factory=list)
    items2: list[str] = Field(default_factory=list)
    values: list[float] = Field(default_factory=list)


class Scene(BaseModel):
    text: str = Field(description="1-3 spoken sentences of narration (15-45 words)")
    visual: Visual


class Chapter(BaseModel):
    title: str = Field(description="chapter name for the YouTube chapter list (max 4 words)")
    scenes: list[Scene]


class Term(BaseModel):
    term: str
    meaning: str = Field(description="plain-English meaning, max 15 words")


class Lesson(BaseModel):
    topic: str = Field(description="the AI concept explained, e.g. 'Retrieval-Augmented Generation (RAG)'")
    news_hook: str = Field(description="one sentence: why this is timely, tied to a headline given (or '' if evergreen)")
    youtube_title: str = Field(description="curiosity title, max 70 characters, contains the concept's name")
    thumbnail_text: str = Field(description="2-4 punchy words for the thumbnail, e.g. 'RAG IN 8 MINUTES'")
    description: str = Field(description="2-3 sentences for the top of the YouTube description, search-friendly")
    tags: list[str] = Field(description="10-15 search tags")
    key_points: list[str] = Field(default_factory=list, description="3-5 takeaways viewers will learn, max 12 words each")
    glossary: list[Term] = Field(default_factory=list, description="3-6 key terms used in the video")
    comment_question: str = Field(default="", description="one question inviting viewers to comment, max 20 words")
    chapters: list[Chapter] = Field(description="5-8 chapters; the first is the hook/intro")
    short_title: str = Field(description="Short's title, max 60 characters, ends with #Shorts")
    short_scenes: list[Scene] = Field(description="5-7 scenes for a 40-50 second vertical Short; the first is a hook")


def words(scenes) -> int:
    return sum(len(s.text.split()) for s in scenes)


def long_scenes(lesson: Lesson) -> list[Scene]:
    return [s for c in lesson.chapters for s in c.scenes]


SYSTEM = f"""You are the writer of "{config.CHANNEL_NAME}", a faceless YouTube channel that explains one AI
concept a day with clean animated diagrams. Viewers are curious people, students and developers.

Style:
- Explain from first principles, in plain spoken English, like a great teacher. Short sentences.
- Use one memorable analogy and one concrete worked example (walk through it step by step).
- Be accurate. Never invent facts, numbers, dates, product names or benchmark results. Only mention
  news that is in the headlines you're given, and only what the headline says.
- Start with a hook in the first 10 seconds (a question or a surprising fact), never "In today's video".
- Say the channel name ("{config.CHANNEL_SPOKEN}") once, near the end, with a short ask to subscribe.
- Write for the ear: no markdown, no lists, no emoji, no URLs in the narration. Spell acronyms the way
  they're said the first time (for example "RAG, retrieval-augmented generation").
- Advertiser-friendly, original wording, honest title (no clickbait the video doesn't deliver).

Long video structure (5-8 chapters): Hook and why it matters now -> What it is (definition + analogy)
-> How it works, step by step -> Worked example -> Strengths and limits -> Where it's heading + recap.
Each scene's narration is 15-45 words, and its graphic shows exactly what that narration says.

Short (vertical, 40-50 s): a punchy standalone version: hook, the core idea in one analogy, the
3-step how-it-works, one surprising fact, and "follow for one AI concept a day".

{VISUAL_GUIDE}"""


def _prompt(headlines: list[dict], done: list[str], bank: list[str], today: date, topic: str = "",
            recent: list[dict] | None = None) -> str:
    heads = "\n".join(f"- [{h['source']}] {h['title']}" + (f" — {h['summary'][:160]}" if h.get("summary") else "")
                      for h in headlines[:40]) or "(no headlines today)"
    pick = (f"Today's concept is fixed: {topic}. Use a headline as the news hook only if one is really about it."
            if topic else
            "Pick the ONE AI concept that today's headlines make most timely and interesting (for example, a new "
            "model launch makes 'Mixture of Experts' or 'context windows' timely; an agent product makes 'AI agents' "
            "timely). It must be a concept that can be taught (not a company or a product), and it must NOT be one "
            "of the already-covered concepts. If nothing in the news points to a good concept, pick from the "
            "evergreen list.")
    fmt = config.FORMATS[today.toordinal() % len(config.FORMATS)]
    past = "\n".join(f"- title: {r['title']} | hook: {r['hook'][:140]}" for r in (recent or [])[:30]) or "(none yet)"
    return f"""Date: {today:%A, %B %d, %Y}

Today's AI headlines (last few days):
{heads}

Already covered (never repeat these): {", ".join(done) or "none yet"}

Evergreen concepts not covered yet: {", ".join(bank[:60])}

{pick}

Today's FORMAT (follow it; it changes every day so the channel never feels templated):
{fmt}

Recent videos on this channel. Do NOT reuse their titles, title pattern, opening hook, analogies or
thumbnail wording; make today's feel fresh:
{past}

Then write the lesson. The long video's narration must total {config.EPISODE_MIN_WORDS}-{config.EPISODE_MAX_WORDS}
words; the Short's narration {config.SHORT_MIN_WORDS}-{config.SHORT_MAX_WORDS} words."""


# ------------------------------------------------------------------ engines

def _claude(contents: list[dict]) -> str:
    import anthropic
    client = anthropic.Anthropic()
    msgs = [{"role": "assistant" if m["role"] == "model" else "user", "content": m["text"]} for m in contents]
    r = client.messages.create(model=config.CLAUDE_MODEL, max_tokens=16000, system=SYSTEM, messages=msgs)
    print(f"  written by {config.CLAUDE_MODEL}")
    return "".join(b.text for b in r.content if b.type == "text")


_GEMINI = "https://generativelanguage.googleapis.com/v1beta"


def _gemini_models(key: str) -> list[str]:
    """GEMINI_MODEL if set, else every Gemini text model the key can use: flash first (newest
    first), then flash-lite, then pro. The free tier's busy models change minute to minute."""
    if os.environ.get("GEMINI_MODEL"):
        return [os.environ["GEMINI_MODEL"]]
    import httpx
    r = httpx.get(f"{_GEMINI}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": key}, timeout=30)
    r.raise_for_status()
    ranked = []
    for m in r.json().get("models", []):
        name = m["name"].removeprefix("models/")
        if ("generateContent" not in m.get("supportedGenerationMethods", []) or not name.startswith("gemini")
                or re.search(r"image|tts|live|audio|embed|omni|customtools|robotics|computer", name)):
            continue
        kind = 0 if re.search(r"flash(?!-lite)", name) else 1 if "flash-lite" in name else 2 if "pro" in name else 9
        if kind == 9:
            continue
        ver = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
        ranked.append((kind, -(float(ver.group(1)) if ver else 99.0), "preview" in name, name))
    models = [n for *_, n in sorted(ranked)]
    print(f"  Gemini models to try: {', '.join(models)}")
    return models or ["gemini-flash-latest"]


class _Gemini:
    def __init__(self):
        self.key = os.environ["GEMINI_API_KEY"]
        self.models = _gemini_models(self.key)

    def __call__(self, contents: list[dict], rounds: int = 6) -> str:
        import time
        import httpx
        body = [{"role": m["role"], "parts": [{"text": m["text"]}]} for m in contents]
        errors = []
        for rnd in range(rounds):
            for model in list(self.models):
                try:
                    r = httpx.post(f"{_GEMINI}/models/{model}:generateContent", headers={"x-goog-api-key": self.key},
                                   timeout=300, json={
                                       "systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": body,
                                       "generationConfig": {"responseMimeType": "application/json",
                                                            "temperature": 0.8, "maxOutputTokens": 24000}})
                except httpx.HTTPError as e:
                    errors.append(f"{model}: {e!r}")
                    continue
                if r.status_code in (400, 403, 404):
                    self.models.remove(model)
                    print(f"  ! {model}: HTTP {r.status_code} (not available, skipping it)")
                    continue
                if r.status_code in (429, 500, 503):
                    errors.append(f"{model}: HTTP {r.status_code} {r.text[:160]}")
                    print(f"  ! {model}: HTTP {r.status_code} (busy or over the free limit)")
                    continue
                r.raise_for_status()
                cand = r.json()["candidates"][0]
                text = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
                self.models = [model] + [m for m in self.models if m != model]  # stick with what works
                print(f"  written by {model}")
                return text
            if not self.models or rnd == rounds - 1:
                break
            print(f"  all Gemini models busy, waiting {60 * (rnd + 1)}s")
            time.sleep(60 * (rnd + 1))
        raise RuntimeError("No Gemini model answered:\n" + "\n".join(errors[-8:]))


def _json(text: str) -> str:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    a, b = text.find("{"), text.rfind("}")
    return text[a:b + 1] if a >= 0 else text


def write_lesson(headlines: list[dict], done: list[str], bank: list[str], today: date, topic: str = "",
                 recent: list[dict] | None = None) -> Lesson:
    import topics
    ask = _claude if os.environ.get("ANTHROPIC_API_KEY") else _Gemini()
    prompt = (_prompt(headlines, done, bank, today, topic, recent) + "\n\nReply with ONE JSON object (no markdown fences) "
              "matching this JSON schema exactly:\n" + json.dumps(Lesson.model_json_schema()))
    contents = [{"role": "user", "text": prompt}]
    best = None
    for attempt in range(6):
        text = ask(contents)
        contents.append({"role": "model", "text": text})
        try:
            lesson = Lesson.model_validate_json(_json(text))
        except ValidationError as e:
            contents.append({"role": "user", "text": f"That JSON doesn't match the schema: {str(e)[:1500]}. "
                                                     "Send the whole corrected JSON object."})
            continue
        problems = check(lesson)
        old = {r["title"].lower() for r in (recent or [])}
        if lesson.youtube_title.lower() in old:
            problems.insert(0, "That title was already used on this channel. Write a new title.")
        if not topic and topics.is_repeat(lesson.topic, done):
            problems.insert(0, f"'{lesson.topic}' was already covered. Pick a different concept and rewrite everything.")
        lw, sw = words(long_scenes(lesson)), words(lesson.short_scenes)
        print(f"  '{lesson.topic}': long {lw} words, short {sw} words, {len(problems)} problems")
        if best is None or (not topics.is_repeat(lesson.topic, done) and lw > words(long_scenes(best))):
            best = lesson
        if not problems:
            return lesson
        contents.append({"role": "user", "text": "Fix these and send the whole JSON again, everything else unchanged:\n- "
                                                 + "\n- ".join(problems[:12])})
    if best is None:
        raise RuntimeError("The writer never returned a valid lesson")
    print("  ! still not perfect after retries, using the best version")
    return best


def check(lesson: Lesson) -> list[str]:
    """Problems the writer must fix: length, and graphics whose data doesn't fit their type."""
    out = []
    lw, sw = words(long_scenes(lesson)), words(lesson.short_scenes)
    if lw < config.EPISODE_MIN_WORDS:
        out.append(f"The long video has {lw} words but needs {config.EPISODE_MIN_WORDS + 80}-{config.EPISODE_MAX_WORDS}: "
                   "add depth (more worked example steps, a second analogy, limits and real use cases), not filler.")
    if sw < config.SHORT_MIN_WORDS or sw > config.SHORT_MAX_WORDS + 15:
        out.append(f"The Short has {sw} words; it needs {config.SHORT_MIN_WORDS}-{config.SHORT_MAX_WORDS}.")
    if len(lesson.key_points) < 3 or len(lesson.glossary) < 3 or not lesson.comment_question:
        out.append("Fill in key_points (3-5), glossary (3-6 terms) and comment_question.")
    if len(lesson.chapters) < 4:
        out.append("Use 5-8 chapters.")
    for where, scenes in [("long", long_scenes(lesson)), ("short", lesson.short_scenes)]:
        for i, s in enumerate(scenes):
            v, n = s.visual, f"{where} scene {i + 1} ({s.visual.type})"
            if v.type in ("bullets", "flow", "cycle", "chat", "vectors", "tokens", "bars", "network") and len(v.items) < 2:
                out.append(f"{n}: needs items.")
            if v.type in ("bars", "network") and len(v.values) != len(v.items):
                out.append(f"{n}: values must have the same count as items.")
            if v.type in ("title", "definition", "stat", "tokens", "vectors") and not v.big:
                out.append(f"{n}: needs big.")
            if v.type == "compare" and (not v.items or not v.items2):
                out.append(f"{n}: needs items and items2.")
    return out
