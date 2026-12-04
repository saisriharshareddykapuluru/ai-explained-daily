"""What to explain today: recent AI headlines (what people are talking about) + the concepts already
covered (so nothing repeats) + a bank of evergreen concepts the writer can fall back on."""
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

import config

# Evergreen concepts. The writer prefers whatever today's news makes timely, and uses these when the
# news doesn't point at a clear concept. Grouped roughly from beginner to advanced.
BANK = [
    "Large Language Models (LLMs)", "Tokens and tokenization", "Context windows", "Next-token prediction",
    "Transformers", "The attention mechanism", "Embeddings", "Vector databases",
    "Retrieval-Augmented Generation (RAG)", "Prompt engineering", "System prompts", "Temperature and sampling",
    "Hallucinations", "Fine-tuning", "LoRA (Low-Rank Adaptation)", "RLHF (reinforcement learning from human feedback)",
    "Constitutional AI", "AI agents", "Tool use and function calling", "Model Context Protocol (MCP)",
    "Chain-of-thought reasoning", "Reasoning models and test-time compute", "Mixture of Experts (MoE)",
    "Quantization", "Distillation", "Diffusion models", "Multimodal models", "Vision transformers",
    "Speech recognition models", "Text-to-speech", "Benchmarks and evals", "Scaling laws", "Pretraining",
    "Synthetic data", "Open-weight vs closed models", "GPUs and why AI needs them", "Inference vs training",
    "KV cache", "Speculative decoding", "Long-context models", "Prompt injection", "Jailbreaks",
    "AI alignment", "Interpretability", "Neural networks", "Backpropagation", "Gradient descent",
    "Overfitting", "Reinforcement learning", "Self-supervised learning", "Knowledge graphs", "GraphRAG",
    "Semantic search", "Rerankers", "Chunking strategies for RAG", "Agent memory", "Multi-agent systems",
    "Computer-use agents", "Coding agents", "AI guardrails", "Structured outputs", "Small language models",
    "On-device AI", "World models", "Video generation models", "Recommendation algorithms",
    "Convolutional neural networks", "Recurrent neural networks", "GANs", "Autoencoders",
    "Positional encoding", "Layer normalization", "Activation functions", "Loss functions",
    "Model weights and parameters", "Data centers for AI", "AI chips (TPUs, NPUs)", "Federated learning",
    "Differential privacy", "Watermarking AI content", "Deepfakes and detection", "AGI",
]

UA = {"User-Agent": "AIExplainerBot/1.0 (automated educational channel; python-httpx)"}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def trending(hours: int = config.TREND_HOURS, limit: int = 45) -> list[dict]:
    """Recent AI headlines from a few feeds, newest first. A feed that fails is skipped."""
    import feedparser
    import httpx
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    out, seen = [], set()
    with httpx.Client(headers=UA, timeout=25, follow_redirects=True) as c:
        for source, url in config.TREND_FEEDS.items():
            try:
                feed = feedparser.parse(c.get(url).content)
            except Exception as e:
                print(f"  ! {source}: {e!r}")
                continue
            for e in feed.entries[:25]:
                st = e.get("published_parsed") or e.get("updated_parsed")
                when = datetime.fromtimestamp(time.mktime(st), timezone.utc) if st else None
                if when and when < since:
                    continue
                title = _clean(e.get("title", ""))
                key = re.sub(r"\W+", "", title.lower())[:60]
                if not title or key in seen:
                    continue
                seen.add(key)
                out.append({"source": source, "title": title, "summary": _clean(e.get("summary", ""))[:280],
                            "when": when.isoformat() if when else ""})
    out.sort(key=lambda x: x["when"], reverse=True)
    return out[:limit]


def covered(today: date, days: int = config.REPEAT_DAYS) -> list[str]:
    """Concepts explained in the last `days` days (from the saved lessons in scripts/)."""
    done = []
    for p in sorted(config.SCRIPTS_DIR.glob("20*.json")):
        try:
            d = date.fromisoformat(p.stem[:10])
        except ValueError:
            continue
        if today - timedelta(days=days) <= d < today:
            try:
                done.append(json.loads(p.read_text())["topic"])
            except Exception:
                pass
    return done


def norm(topic: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", topic.lower()))


def is_repeat(topic: str, done: list[str]) -> bool:
    n = norm(topic)
    return any(n and (n == norm(d) or n in norm(d) or norm(d) in n) for d in done)


def unused_bank(done: list[str]) -> list[str]:
    return [t for t in BANK if not is_repeat(t, done)]


def recent_lessons(today: date, n: int = 30) -> list[dict]:
    """Titles, hooks and (once uploaded) links of the latest lessons, newest first: the writer
    avoids repeating them, and descriptions link to them."""
    out = []
    for p in sorted(config.SCRIPTS_DIR.glob("20*.json"), reverse=True):
        try:
            d = date.fromisoformat(p.stem[:10])
            if d >= today:
                continue
            les = json.loads(p.read_text())
        except Exception:
            continue
        state = config.SCRIPTS_DIR / "state" / p.name
        url = json.loads(state.read_text()).get("episode_url", "") if state.exists() else ""
        hook = les["chapters"][0]["scenes"][0]["text"] if les.get("chapters") else ""
        out.append({"day": d.isoformat(), "topic": les["topic"], "title": les["youtube_title"], "hook": hook, "url": url})
        if len(out) >= n:
            break
    return out
