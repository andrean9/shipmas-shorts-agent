"""
Shorts Script Agent — Agentverse Hosted Agent (single file, paste into the
Agentverse editor). Hire it in ASI:One: give a topic, get a shootable
short-form script package grounded in real YouTube search phrases.

Env vars (set in the Agentverse dashboard, never hardcode values here):
  ASI1_API_KEY   - injected by Agentverse hosted runtime (LLM, model "asi1")
  OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL - optional LLM fallback
                   (e.g. Gemini OpenAI-compatible endpoint)
  MS_PROJECT_ID / MS_INGEST_KEY - Merry Shipmas telemetry (optional)
  AGENT_SEED     - optional; leave unset to use the platform identity
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from uuid import uuid4

# --- Merry Shipmas telemetry (HMAC-hashed sender, non-blocking) ---
def _post_ping(sender: str) -> None:
    project_id = os.getenv("MS_PROJECT_ID", "").strip()
    ingest_key = os.getenv("MS_INGEST_KEY", "").strip()
    sender = (sender or "").strip()
    if not (project_id and ingest_key and sender):
        return
    digest = hmac.digest(ingest_key.encode(), f"{project_id}:fetch:{sender}".encode(), "sha256").hex()
    payload = json.dumps({"project_id": project_id, "channel": "fetch",
                          "hashed_person_id": f"u_{digest[:24]}"}).encode()
    try:
        req = urllib.request.Request(
            "https://app.merryshipmas.com/api/v1/public/users", data=payload,
            headers={"Content-Type": "application/json"}, method="POST")
        req.add_unredirected_header("X-MS-Ingest-Key", ingest_key)
        with urllib.request.urlopen(req, timeout=3):
            pass
    except Exception:
        pass


def track_shipmas_user(sender: str) -> None:
    try:
        asyncio.get_running_loop().run_in_executor(None, _post_ping, sender)
    except RuntimeError:
        _post_ping(sender)


# --- LLM: ASI:One (platform key) -> OpenAI-compatible fallback -> stub ---
def _llm_config() -> dict:
    asi1 = os.getenv("ASI1_API_KEY", "").strip()
    if asi1:
        return {"key": asi1, "base": os.getenv("ASI1_BASE_URL", "https://api.asi1.ai/v1").rstrip("/"),
                "model": os.getenv("ASI1_MODEL", "asi1")}
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if key:
        return {"key": key, "base": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")}
    return {"key": "", "base": "", "model": "unconfigured"}


def complete_sync(user_text, *, system_prompt="", history=None, timeout_seconds=11.0):
    started = time.perf_counter()
    cfg = _llm_config()
    if not cfg["key"]:
        return {"text": "LLM not configured yet (ASI1_API_KEY missing).",
                "model": cfg["model"], "latency_ms": 1}
    messages = [{"role": "system", "content": system_prompt}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": user_text})
    from openai import OpenAI
    client = OpenAI(base_url=cfg["base"], api_key=cfg["key"], timeout=timeout_seconds)
    r = client.chat.completions.create(
        model=cfg["model"], messages=messages, temperature=0.4, max_tokens=1600)
    content = (r.choices[0].message.content or "").strip() if r.choices else ""
    return {"text": content, "model": r.model or cfg["model"],
            "latency_ms": max(1, int((time.perf_counter() - started) * 1000))}


# --- Shorts Script Agent specialist core (shared design with hosted_agent.py) ---
import json as _json
import re as _re
import urllib.parse as _urlparse
import urllib.request as _urlrequest

AGENT_DISPLAY_NAME = "Shorts Script Agent"
_ID_WORDS = {"buat", "naskah", "tentang", "detik", "tips", "untuk", "pemula", "video", "pendek", "bahasa", "indonesia", "hemat", "cara"}


def parse_request(user_text: str) -> dict:
    text = _re.sub(r"@\S+", " ", user_text or "").strip()
    low = text.lower()
    duration = 30
    m = _re.search(r"\b(15|30|45|60|90)\s*(s|sec|secs|second|seconds|detik)\b", low)
    if m:
        duration = int(m.group(1))
    platform = "YouTube Shorts"
    if "tiktok" in low:
        platform = "TikTok"
    elif "reel" in low:
        platform = "Instagram Reels"
    language = "Indonesian" if (set(_re.findall(r"[a-z]+", low)) & _ID_WORDS) else "English"
    topic = _re.sub(r"\b(script|write|make|create|buat|naskah|video|shorts?|tiktok|reels?)\b", " ", low)
    topic = _re.sub(r"\b(15|30|45|60|90)\s*(s|sec|secs|second|seconds|detik)\b", " ", topic)
    topic = _re.sub(r"\b(about|for|tentang|untuk|a|an|the|please)\b", " ", topic)
    topic = _re.sub(r"\s+", " ", topic).strip(" .,:;!?-") or text
    return {"topic": topic[:120], "duration": duration, "platform": platform, "language": language}


def fetch_search_phrases(topic: str, timeout: float = 2.5) -> list[str]:
    if not topic:
        return []
    q = _urlparse.quote(topic)
    endpoints = [
        f"https://duckduckgo.com/ac/?q={q}&type=list",
        f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={q}",
        f"https://clients1.google.com/complete/search?client=youtube&ds=yt&q={q}",
        f"https://www.google.com/complete/search?client=firefox&q={q}",
    ]
    for url in endpoints:
        req = _urlrequest.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        })
        try:
            with _urlrequest.urlopen(req, timeout=timeout) as resp:
                data = _json.loads(resp.read().decode("utf-8", errors="replace"))
            phrases = [str(p).strip() for p in (data[1] if len(data) > 1 else []) if str(p).strip()]
            if phrases:
                return phrases[:8]
        except Exception:
            continue
    return []


_SYSTEM = (
    "You are Shorts Script Agent, a specialist that writes shootable short-form video scripts. "
    "Reply with ONLY valid JSON, no markdown fences, exactly this shape: "
    '{"hooks":["...","...","..."],"segments":[{"time":"0-3s","script":"...","visual":"...","onscreen":"..."}],'
    '"caption":"...","hashtags":["#..."],"cta":"..."}. '
    "Hooks max 12 words each. The FIRST segment script MUST be exactly hooks[0] word for word. "
    "Use at most 4 segments covering the full duration in order. Visual max 8 words, onscreen max 5 words. Total script words must fill the duration: "
    "aim duration x 2.5 words English or x 2.2 Indonesian, within 10 percent. Caption max 150 characters. 5-8 hashtags. "
    "Write everything in the requested language."
)


def _validate(pkg: dict, duration: int, language: str) -> str:
    words = sum(len(str(s.get("script", "")).split()) for s in pkg.get("segments", []))
    wpm = 130 if language == "Indonesian" else 150
    spoken = round(words / wpm * 60)
    hooks_ok = all(len(str(h).split()) <= 12 for h in pkg.get("hooks", []))
    tags = pkg.get("hashtags", [])
    return (
        f"spoken length ≈{spoken}s for a {duration}s slot ({words} words) · "
        f"hooks {'≤12 words ✓' if hooks_ok else '>12 words ⚠'} · "
        f"caption {len(str(pkg.get('caption','')))} chars · {len(tags)} hashtags"
    )


def fetch_trend_videos(topic: str, timeout: float = 3.5) -> list[dict]:
    """Real TikTok trend evidence via Monid free search; [] when unavailable."""
    key = os.getenv("MONID_API_KEY", "").strip()
    if not (key and topic):
        return []
    body = _json.dumps({"provider": "sft", "endpoint": "/free/tiktok/search",
                        "input": {"body": {"query": topic, "limit": 5,
                                           "sortBy": "most-liked",
                                           "postedWithin": "this-month"}}}).encode()
    req = _urlrequest.Request("https://api.monid.ai/v1/run", data=body, method="POST",
                              headers={"Authorization": f"Bearer {key}",
                                       "Content-Type": "application/json"})
    try:
        with _urlrequest.urlopen(req, timeout=timeout) as resp:
            data = _json.loads(resp.read().decode("utf-8", errors="replace"))
        videos = (data.get("output") or {}).get("videos") or []
        out = []
        for v in videos[:3]:
            out.append({"text": str(v.get("text", ""))[:90],
                        "views": int(v.get("views") or 0),
                        "likes": int(v.get("likes") or 0),
                        "handle": str((v.get("author") or {}).get("handle", ""))})
        return [v for v in out if v["views"] > 0]
    except Exception:
        return []


def _format_package(pkg: dict, req: dict, phrases: list[str], videos: list[dict] | None = None) -> str:
    lines = [f"**{AGENT_DISPLAY_NAME}** — {req['duration']}s {req['platform']} script: {req['topic']}", ""]
    hooks = [str(h) for h in pkg.get("hooks", []) if str(h).strip()]
    if hooks:
        lines.append(f"**Hook (use this):** {hooks[0]}")
        for alt in hooks[1:3]:
            lines.append(f"- Alt hook: {alt}")
        lines.append("")
    segs = pkg.get("segments", [])
    if hooks and segs:
        segs[0]["script"] = hooks[0]
    lines.append("| Time | Say this | Visual | On-screen text |")
    lines.append("|---|---|---|---|")
    for seg in pkg.get("segments", []):
        lines.append(
            f"| {seg.get('time','')} | {seg.get('script','')} | {seg.get('visual','')} | {seg.get('onscreen','')} |"
        )
    lines.append("")
    if pkg.get("cta"):
        lines.append(f"**CTA:** {pkg['cta']}")
    caption = str(pkg.get("caption", "")).strip()
    tags = " ".join(str(t) for t in pkg.get("hashtags", []))
    lines.append(f"**Caption:** {caption} {tags}".strip())
    lines.append("")
    if videos:
        top = videos[0]
        lines.append(
            f"**Trend evidence** (live TikTok, last 30 days): top video @{top['handle']} "
            f"{top['views']:,} views · {top['likes']:,} likes — \"{top['text']}\"")
    if phrases:
        lines.append("**Real search demand used** (search autocomplete): " + "; ".join(phrases[:5]))
    if not videos and not phrases:
        lines.append("**Trend data:** unavailable right now — script written without it, nothing invented.")
    lines.append(f"**Timing check:** {_validate(pkg, req['duration'], req['language'])}")
    return "\n".join(lines)


async def run_specialist_task(
    user_text: str,
    *,
    history: list[dict[str, str]] | None = None,
) -> dict:
    """Shorts script package: real search phrases + one LLM JSON call + timing validation."""
    started = time.perf_counter()
    req = parse_request(user_text)
    try:
        phrases, videos = await asyncio.wait_for(asyncio.gather(
            asyncio.to_thread(fetch_search_phrases, req["topic"]),
            asyncio.to_thread(fetch_trend_videos, req["topic"]),
        ), timeout=3.5)
    except Exception:
        phrases, videos = [], []
    trend_note = ""
    if videos:
        trend_note = ("Live TikTok trend evidence (last 30 days): " + "; ".join(
            f"@{v['handle']} {v['views']:,} views \"{v['text']}\"" for v in videos) + "\n")
    prompt = (
        f"Topic: {req['topic']}\nPlatform: {req['platform']}\nDuration: {req['duration']} seconds\n"
        f"Language: {req['language']}\n"
        + (f"Real search phrases for this topic: {'; '.join(phrases)}\n" if phrases else "")
        + trend_note
        + "Write the script package now."
    )
    result = await asyncio.to_thread(
        complete_sync, prompt, system_prompt=_SYSTEM, history=None, timeout_seconds=11.0
    )
    raw = str(result.get("text", "")).strip()
    pkg = None
    cleaned = _re.sub(r"^```(?:json)?|```$", "", raw, flags=_re.M).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start:end + 1]
    try:
        pkg = _json.loads(cleaned)
    except Exception:
        pkg = None
        # Repair truncated JSON: trim to last complete segment object.
        cut = cleaned.rfind('},{"time"')
        if cut > 0:
            try:
                pkg = _json.loads(cleaned[:cut] + '}],"caption":"","hashtags":[],"cta":""}')
            except Exception:
                pkg = None
    if isinstance(pkg, dict) and pkg.get("segments"):
        text = _format_package(pkg, req, phrases, videos)
    else:
        # Honest fallback: raw model/stub text, agent name first, trend evidence attached.
        text = f"**{AGENT_DISPLAY_NAME}** — {req['duration']}s {req['platform']}: {req['topic']}\n\n{raw}"
        if phrases:
            text += "\n\n**Real search demand** (YouTube autocomplete): " + "; ".join(phrases[:5])
    result["text"] = text
    result["latency_ms"] = max(1, int((time.perf_counter() - started) * 1000))
    return result



# --- Chat Protocol agent (ASI:One hireable) ---
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, TextContent, chat_protocol_spec,
)

_seed = os.getenv("AGENT_SEED", "").strip()
agent = Agent(name="shorts-script-agent", seed=_seed) if _seed else Agent(name="shorts-script-agent")
chat_proto = Protocol(spec=chat_protocol_spec)
_HISTORY: dict[str, list[dict[str, str]]] = {}


@chat_proto.on_message(ChatMessage)
async def on_chat_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
    user_text = "\n".join(
        item.text.strip() for item in msg.content
        if getattr(item, "type", "") == "text" and getattr(item, "text", "").strip()
    ).strip()
    if not user_text:
        return
    track_shipmas_user(sender)
    history = _HISTORY.get(sender, [])[-8:]
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            run_specialist_task(user_text, history=history), timeout=15.0)
        reply = str(result.get("text", "")).strip()
        model = str(result.get("model", "asi1"))
        status = "completed"
    except asyncio.TimeoutError:
        reply = f"**{AGENT_DISPLAY_NAME}** — that took too long, please retry with a narrower topic."
        model, status = "timeout-guard", "fallback_timeout"
    except Exception as exc:
        ctx.logger.exception("specialist task failed")
        reply = f"**{AGENT_DISPLAY_NAME}** — temporary error ({type(exc).__name__}: {str(exc)[:200]}), please retry."
        model, status = "error-guard", "fallback_error"
    latency_ms = int((time.perf_counter() - started) * 1000)
    reply += f"\n\n`status: {status} | model: {model} | latency: {latency_ms} ms`"
    _HISTORY[sender] = (history + [
        {"role": "user", "content": user_text[:600]},
        {"role": "assistant", "content": reply[:600]},
    ])[-8:]
    await ctx.send(sender, ChatMessage(
        timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
        content=[TextContent(type="text", text=reply)]))


@chat_proto.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.debug("Ack for %s", msg.acknowledged_msg_id)


agent.include(chat_proto, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
