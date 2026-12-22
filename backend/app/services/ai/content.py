"""Feed content writing and banner/avatar image generation for other modules."""

from __future__ import annotations

import nh3

from app.repositories.base import Database
from app.services import storage
from app.services.ai import gateway

ALLOWED_TAGS = {"h2", "h3", "h4", "p", "ul", "ol", "li", "strong", "em", "b", "i", "a", "blockquote", "br", "code", "pre"}
WORDS = {"short": "about 200 words", "medium": "about 500 words", "long": "about 1,000 words"}
SIZES = {"banner": "1536x1024", "avatar": "1024x1024"}

SYSTEM = (
    "You write content for a website's feed (blogs, events, event reports, technology news, announcements, "
    "articles). Write accurate, well-structured, original prose. Never invent statistics, quotes, people, dates "
    "or prices: where a fact is needed and not given, write a clear placeholder in square brackets like "
    "[event date]. Output only an HTML fragment using these tags: h2, h3, p, ul, ol, li, strong, em, a, blockquote. "
    "No <html>, <head>, <body>, inline styles, scripts or images. Do not repeat the title as a heading."
)


def sanitize(html: str) -> str:
    text = html.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("\n") + 1:] if "\n" in text else text
    return nh3.clean(text, tags=ALLOWED_TAGS, attributes={"a": {"href", "title"}}, url_schemes={"https", "http", "mailto"},
                     link_rel="noopener noreferrer nofollow")


def write_feed(db: Database, *, uid: str, title: str, type: str, tone: str, prompt: str, length: str) -> dict:
    user = (f"Content type: {type}\nTitle: {title or '(none yet — write one as the first paragraph in <strong>)'}\n"
            f"Tone: {tone}\nLength: {WORDS.get(length, WORDS['medium'])}\n"
            f"Brief from the editor:\n{prompt or '(no brief — write from the title)'}")
    max_tokens = {"short": 700, "medium": 1600, "long": 3000}.get(length, 1600)
    result, call = gateway.run_text(db, uid=uid, feature="feed_content", system=SYSTEM, prompt=user, max_tokens=max_tokens)
    return {"text": sanitize(result.text), "provider": call["provider"], "model": call["model"],
            "inputTokens": result.input_tokens, "outputTokens": result.output_tokens,
            "estimatedCost": call["estimatedCost"]}


def image(db: Database, *, uid: str, kind: str, prompt: str) -> dict:
    feature = "banner_image" if kind == "banner" else "avatar_image"
    style = ("Wide website banner, clean composition with space for a headline, no text or watermarks."
             if kind == "banner" else "Square avatar, centred subject, simple background, no text.")
    result, call = gateway.run_image(db, uid=uid, feature=feature, prompt=f"{prompt.strip()}\n\n{style}", size=SIZES[kind])
    asset = storage.store_bytes(db, result.data, kind="ai", uploaded_by=uid, filename=f"ai-{kind}", public=True,
                                related=f"ai:{kind}")
    return {"assetId": asset["id"], "url": asset["url"], "provider": call["provider"], "model": call["model"],
            "estimatedCost": call["estimatedCost"]}
