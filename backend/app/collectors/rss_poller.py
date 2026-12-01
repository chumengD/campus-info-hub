import json
from datetime import datetime
from time import mktime
from typing import Any
import feedparser
import httpx
from bs4 import BeautifulSoup
from sqlmodel import Session
from app.collectors.web_scraper import BROWSER_HEADERS, fetch_single_article
from app.models import SourceChannel, now_local
from app.pipeline.ingestor import ingest_item


async def sync_rss_channel(session: Session, channel: SourceChannel) -> dict[str, Any]:
    """Standard RSS/Atom poller (compatible with WeWe-RSS feeds)."""
    now = now_local()
    channel.last_check_at = now
    try:
        cfg = json.loads(channel.config_json or "{}")
    except Exception:
        cfg = {}

    rss_url = (cfg.get("url") or "").strip()
    if not rss_url:
        channel.status = "error"
        channel.last_error = "RSS 订阅地址为空"
        session.add(channel)
        session.commit()
        return {"ok": False, "error": channel.last_error, "created": 0}

    try:
        async with httpx.AsyncClient(headers=BROWSER_HEADERS, follow_redirects=True, timeout=20.0) as client:
            resp = await client.get(rss_url)
            resp.raise_for_status()
            feed = feedparser.parse(resp.text)

        created_count = 0
        entries = (feed.entries or [])[:12]
        for entry in entries:
            link = str(entry.get("link") or entry.get("id") or "").strip()
            title = str(entry.get("title") or "").strip()
            if not link and not title:
                continue

            raw_html = ""
            if entry.get("content") and isinstance(entry.get("content"), list):
                raw_html = entry["content"][0].get("value", "")
            elif entry.get("summary"):
                raw_html = str(entry.get("summary"))

            body_text = BeautifulSoup(raw_html, "lxml").get_text("\n", strip=True) if raw_html else ""
            if len(body_text) < 40 and link.startswith("http"):
                try:
                    art = await fetch_single_article(link)
                    if art.get("content"):
                        body_text = art["content"]
                except Exception:
                    pass

            if not body_text:
                body_text = title

            pub_dt = now
            if entry.get("published_parsed"):
                try:
                    pub_dt = datetime.fromtimestamp(mktime(entry.published_parsed)).replace(microsecond=0)
                except Exception:
                    pub_dt = now

            outcome = await ingest_item(
                session,
                source_type="wechat_mp" if "weixin" in link or cfg.get("is_wechat_mp", True) else "rss",
                external_id=link or f"rss:{channel.id}:{title}",
                title=title,
                raw_content=body_text,
                channel_id=channel.id,
                channel_name=channel.name,
                school_tag=channel.school_tag,
                sender_name=str(feed.feed.get("title") or channel.name),
                source_url=link,
                published_at=pub_dt,
            )
            if outcome.status == "created":
                created_count += 1

        channel.status = "ok"
        channel.last_success_at = now_local()
        channel.last_error = None
        session.add(channel)
        session.commit()
        return {"ok": True, "checked": len(entries), "created": created_count}
    except Exception as exc:
        channel.status = "error"
        channel.last_error = str(exc)[:300]
        session.add(channel)
        session.commit()
        return {"ok": False, "error": channel.last_error, "created": 0}
