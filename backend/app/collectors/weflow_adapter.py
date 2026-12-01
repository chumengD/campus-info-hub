import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Optional
import httpx
from sqlmodel import Session, select
from app.collectors.web_scraper import fetch_single_article
from app.models import SourceChannel, now_local
from app.pipeline.group_buffer import group_buffer_manager
from app.pipeline.ingestor import ingest_item
from app.settings_store import get_all_settings, parse_whitelist


def parse_wechat_appmsg_xml(raw_xml: str) -> dict[str, str]:
    """Extract title, description, url, and filename from WeChat AppMsg XML."""
    if "<msg" not in raw_xml and "<appmsg" not in raw_xml:
        return {}
    xml_start = raw_xml.find("<msg")
    if xml_start == -1:
        xml_start = raw_xml.find("<appmsg")
    cleaned = raw_xml[xml_start:]
    try:
        root = ET.fromstring(cleaned)
        found_appmsg = root.find(".//appmsg")
        appmsg = found_appmsg if found_appmsg is not None else root
        msg_type = (appmsg.findtext("type") or "").strip()
        title = (appmsg.findtext("title") or "").strip()
        des = (appmsg.findtext("des") or "").strip()
        url = (appmsg.findtext("url") or "").strip()
        return {"app_type": msg_type, "title": title, "des": des, "url": url}
    except Exception:
        title_m = re.search(r"<title><!\[CDATA\[(.*?)\]\]></title>|<title>(.*?)</title>", raw_xml, re.S)
        url_m = re.search(r"<url><!\[CDATA\[(.*?)\]\]></url>|<url>(.*?)</url>", raw_xml, re.S)
        des_m = re.search(r"<des><!\[CDATA\[(.*?)\]\]></des>|<des>(.*?)</des>", raw_xml, re.S)
        type_m = re.search(r"<type>(\d+)</type>", raw_xml)
        return {
            "app_type": type_m.group(1) if type_m else "",
            "title": (title_m.group(1) or title_m.group(2) or "").strip() if title_m else "",
            "url": (url_m.group(1) or url_m.group(2) or "").strip() if url_m else "",
            "des": (des_m.group(1) or des_m.group(2) or "").strip() if des_m else "",
        }


async def process_weflow_message(
    session: Session,
    msg: dict[str, Any],
    *,
    group_whitelist: list[str],
    mp_whitelist: list[str],
    channel: Optional[SourceChannel] = None,
) -> dict[str, Any]:
    """
    Normalize a single WeFlow / ChatLab message item:
    Supports both WeChat group messages (@chatroom) and followed Official Account pushes (gh_*).
    """
    talker = str(msg.get("talker") or msg.get("roomId") or msg.get("conversationId") or "").strip()
    talker_name = str(msg.get("talkerName") or msg.get("roomName") or msg.get("accountName") or talker).strip()
    sender_name = str(msg.get("senderName") or msg.get("sender") or talker_name or "微信用户").strip()
    msg_id = str(msg.get("id") or msg.get("msgSvrId") or msg.get("localId") or "").strip()
    raw_content = str(msg.get("content") or msg.get("text") or "").strip()
    msg_type = str(msg.get("type") or msg.get("localType") or "1").lower()

    ts_raw = msg.get("createTime") or msg.get("timestamp")
    if isinstance(ts_raw, (int, float)) and ts_raw > 0:
        if ts_raw > 1e12:
            ts_raw = ts_raw / 1000.0
        pub_dt = datetime.fromtimestamp(ts_raw).replace(microsecond=0)
    else:
        pub_dt = now_local()

    is_mp = talker.startswith("gh_") or bool(msg.get("isOfficialAccount")) or (
        "mp.weixin.qq.com" in raw_content and not talker.endswith("@chatroom")
    )
    is_group = talker.endswith("@chatroom") or bool(msg.get("isChatRoom")) or bool(msg.get("isGroup"))

    # Branch 1: Followed WeChat Official Account article push
    if is_mp:
        if mp_whitelist and not any(w in (talker, talker_name, sender_name) for w in mp_whitelist):
            return {"handled": False, "reason": "mp_not_in_whitelist"}

        parsed_xml = parse_wechat_appmsg_xml(raw_content)
        art_url = str(msg.get("url") or parsed_xml.get("url") or "").strip()
        art_title = str(msg.get("title") or parsed_xml.get("title") or "").strip()
        art_summary = parsed_xml.get("des") or ""

        if not art_url:
            m_url = re.search(r"https?://mp\.weixin\.qq\.com/s[^\s\"'<>]+", raw_content)
            if m_url:
                art_url = m_url.group(0)

        if not art_url and not art_title:
            return {"handled": False, "reason": "empty_mp_push"}

        body_text = f"{art_title}\n{art_summary}".strip()
        body_html = ""
        attachments: list[dict[str, str]] = []
        if art_url:
            try:
                detail = await fetch_single_article(art_url)
                if detail.get("content"):
                    body_text = detail["content"]
                body_html = detail.get("html") or ""
                if detail.get("title") and not art_title:
                    art_title = detail["title"]
                attachments = detail.get("attachments") or []
            except Exception:
                body_text = f"{art_title}\n{art_summary}\n原文链接：{art_url}".strip()

        outcome = await ingest_item(
            session,
            source_type="wechat_mp",
            external_id=art_url or f"mp:{talker}:{msg_id}",
            title=art_title or f"{talker_name} 公众号推文",
            raw_content=body_text,
            raw_html=body_html,
            channel_id=channel.id if channel else None,
            channel_name=talker_name or "微信公众号",
            school_tag=channel.school_tag if channel else "通用",
            sender_name=talker_name,
            source_url=art_url,
            attachments=attachments,
            published_at=pub_dt,
        )
        return {"handled": True, "kind": "wechat_mp", "status": outcome.status}

    # Branch 2: WeChat Group Chat
    if is_group:
        if group_whitelist and not any(w in (talker, talker_name) for w in group_whitelist):
            return {"handled": False, "reason": "wechat_group_not_in_whitelist"}

        text = ""
        atts: list[dict[str, str]] = []
        link_url = ""

        if msg_type in ("3", "image", "img"):
            text = "[微信群图片]"
            atts.append({"name": "微信群图片", "url": "", "kind": "image"})
        elif msg_type in ("47", "emoji", "sticker"):
            return {"handled": False, "reason": "sticker_ignored"}
        elif "<appmsg" in raw_content or msg_type in ("49", "appmsg", "file", "link"):
            parsed = parse_wechat_appmsg_xml(raw_content)
            app_type = parsed.get("app_type", "")
            title = parsed.get("title") or str(msg.get("fileName") or "")
            url = parsed.get("url") or str(msg.get("url") or "")
            if app_type == "6" or msg_type == "file":
                fname = title or "微信群文件"
                text = f"[微信群文件: {fname}]"
                atts.append({"name": fname, "url": url, "kind": "file"})
            elif url or title:
                text = f"[分享链接: {title}] {url}".strip()
                link_url = url
            else:
                text = raw_content
        else:
            # Strip sender prefix "wxid_xxx:\n" sometimes present in raw WCDB group content
            cleaned = re.sub(r"^[a-zA-Z0-9_\-]{5,32}:\n", "", raw_content)
            text = cleaned
            m_url = re.search(r"https?://[^\s<>\"')）]+", text)
            if m_url:
                link_url = m_url.group(0)

        accepted = group_buffer_manager.push_message(
            source_type="wechat_group",
            group_id=talker,
            group_name=talker_name or f"微信群({talker})",
            message_id=msg_id or f"{int(pub_dt.timestamp())}",
            sender_name=sender_name,
            text=text,
            attachments=atts,
            source_url=link_url,
            channel_id=channel.id if channel else None,
            school_tag=channel.school_tag if channel else "通用",
            timestamp=pub_dt,
        )
        return {"handled": accepted, "kind": "wechat_group"}

    return {"handled": False, "reason": "private_chat_ignored"}


async def poll_local_weflow(session: Session) -> dict[str, Any]:
    """Poll local WeFlow HTTP API (default http://127.0.0.1:5031) when enabled."""
    settings = get_all_settings(session)
    channel = session.exec(
        select(SourceChannel).where(SourceChannel.source_type == "wechat_group")
    ).first()

    if settings.get("weflow_poll_enabled", "false").lower() != "true":
        return {"ok": True, "skipped": True}

    base_url = (settings.get("weflow_base_url") or "http://127.0.0.1:5031").rstrip("/")
    group_wl = parse_whitelist(settings.get("wechat_group_whitelist", ""))
    mp_wl = parse_whitelist(settings.get("wechat_mp_whitelist", ""))

    now = now_local()
    if channel:
        channel.last_check_at = now

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            # Probe recent sessions / messages from WeFlow HTTP API v1
            resp = await client.get(f"{base_url}/api/v1/sessions", params={"limit": 30})
            resp.raise_for_status()
            sessions_payload = resp.json()
            session_list = (
                sessions_payload.get("data")
                if isinstance(sessions_payload, dict) and isinstance(sessions_payload.get("data"), list)
                else sessions_payload
                if isinstance(sessions_payload, list)
                else []
            )

            handled_count = 0
            for sess in session_list:
                if not isinstance(sess, dict):
                    continue
                talker = str(sess.get("username") or sess.get("talker") or sess.get("id") or "")
                t_name = str(sess.get("displayName") or sess.get("nickname") or sess.get("remark") or talker)
                is_group = talker.endswith("@chatroom")
                is_mp = talker.startswith("gh_")
                if not (is_group or is_mp):
                    continue
                if is_group and group_wl and not any(w in (talker, t_name) for w in group_wl):
                    continue
                if is_mp and mp_wl and not any(w in (talker, t_name) for w in mp_wl):
                    continue

                m_resp = await client.get(
                    f"{base_url}/api/v1/messages",
                    params={"talker": talker, "limit": 15},
                )
                if m_resp.status_code != 200:
                    continue
                m_data = m_resp.json()
                msgs = (
                    m_data.get("data")
                    if isinstance(m_data, dict) and isinstance(m_data.get("data"), list)
                    else m_data.get("messages")
                    if isinstance(m_data, dict) and isinstance(m_data.get("messages"), list)
                    else m_data
                    if isinstance(m_data, list)
                    else []
                )
                for m in msgs:
                    if not isinstance(m, dict):
                        continue
                    m.setdefault("talker", talker)
                    m.setdefault("talkerName", t_name)
                    res = await process_weflow_message(
                        session,
                        m,
                        group_whitelist=group_wl,
                        mp_whitelist=mp_wl,
                        channel=channel,
                    )
                    if res.get("handled"):
                        handled_count += 1

        if channel:
            channel.status = "ok"
            channel.last_success_at = now_local()
            channel.last_error = None
            session.add(channel)
            session.commit()
        return {"ok": True, "handled": handled_count}
    except Exception as exc:
        if channel:
            channel.status = "offline"
            channel.last_error = f"连接本地 WeFlow ({base_url}) 失败: {str(exc)[:180]}"
            session.add(channel)
            session.commit()
        return {"ok": False, "error": str(exc)}
