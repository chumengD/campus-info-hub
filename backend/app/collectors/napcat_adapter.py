import json
import re
from datetime import datetime
from typing import Any
from sqlmodel import Session, select
from app.models import SourceChannel, now_local
from app.pipeline.group_buffer import group_buffer_manager
from app.settings_store import get_setting, parse_whitelist


def parse_onebot_segments(message: Any, raw_message: str = "") -> tuple[str, list[dict[str, str]], str]:
    """
    Parse OneBot v11 message array or CQ string according to v1 scope:
    - Keep plain text, @全体成员, group notices, and shared link titles/URLs
    - Convert images and group files to metadata placeholders without parsing content
    """
    text_parts: list[str] = []
    attachments: list[dict[str, str]] = []
    first_url = ""

    if isinstance(message, list):
        for seg in message:
            if not isinstance(seg, dict):
                continue
            seg_type = seg.get("type", "")
            data = seg.get("data") or {}
            if seg_type == "text":
                t = data.get("text", "")
                if t:
                    text_parts.append(t)
            elif seg_type == "at":
                qq = str(data.get("qq", ""))
                if qq == "all":
                    text_parts.append("@全体成员 ")
                else:
                    name = data.get("name") or qq
                    text_parts.append(f"@{name} ")
            elif seg_type == "image":
                fname = data.get("summary") or data.get("file") or "图片"
                # Skip obvious sticker summary like [动画表情]
                if "动画表情" in str(fname) or str(data.get("sub_type", "")) == "1":
                    continue
                text_parts.append("[群图片]")
                attachments.append({"name": str(fname)[:60], "url": str(data.get("url", "")), "kind": "image"})
            elif seg_type == "file":
                fname = str(data.get("file") or data.get("name") or "群文件")
                text_parts.append(f"[群文件: {fname}]")
                attachments.append({"name": fname, "url": str(data.get("url", "")), "kind": "file"})
            elif seg_type in ("json", "xml"):
                raw_card = str(data.get("data", ""))
                try:
                    j = json.loads(raw_card)
                    meta = j.get("meta") or {}
                    detail = next(iter(meta.values()), {}) if isinstance(meta, dict) and meta else {}
                    card_title = j.get("prompt") or detail.get("title") or detail.get("desc") or "分享链接"
                    card_url = detail.get("qqdocurl") or detail.get("jumpUrl") or detail.get("url") or ""
                    text_parts.append(f"[链接卡片: {card_title}] {card_url}".strip())
                    if card_url and not first_url:
                        first_url = card_url
                except Exception:
                    url_m = re.search(r"https?://[^\s\"'<>]+", raw_card)
                    if url_m:
                        first_url = first_url or url_m.group(0)
                        text_parts.append(f"[分享链接] {url_m.group(0)}")
    else:
        raw = str(message or raw_message or "")
        # Handle CQ codes
        raw = re.sub(r"\[CQ:at,qq=all[^\]]*\]", "@全体成员 ", raw)
        raw = re.sub(r"\[CQ:at,qq=(\d+)[^\]]*\]", r"@\1 ", raw)
        for m in re.finditer(r"\[CQ:file,[^\]]*?(?:file|name)=([^,\]]+)[^\]]*\]", raw):
            fname = m.group(1)
            attachments.append({"name": fname, "url": "", "kind": "file"})
        raw = re.sub(r"\[CQ:file,[^\]]*?(?:file|name)=([^,\]]+)[^\]]*\]", r"[群文件: \1]", raw)
        if "[CQ:image" in raw and "subType=1" not in raw and "动画表情" not in raw:
            attachments.append({"name": "群图片", "url": "", "kind": "image"})
            raw = re.sub(r"\[CQ:image[^\]]*\]", "[群图片]", raw)
        else:
            raw = re.sub(r"\[CQ:image[^\]]*\]", "", raw)
        raw = re.sub(r"\[CQ:[^\]]+\]", "", raw)
        text_parts.append(raw)

    joined = "".join(text_parts).strip()
    if not first_url:
        m_url = re.search(r"https?://[^\s<>\"')）]+", joined)
        if m_url:
            first_url = m_url.group(0)

    return joined, attachments, first_url


def handle_onebot_event(session: Session, payload: dict[str, Any]) -> dict[str, Any]:
    post_type = payload.get("post_type")
    # Ignore heartbeat / meta_event while updating online health status
    qq_channel = session.exec(
        select(SourceChannel).where(SourceChannel.source_type == "qq_group")
    ).first()
    now = now_local()

    if post_type == "meta_event":
        if qq_channel:
            qq_channel.status = "ok"
            qq_channel.last_check_at = now
            qq_channel.last_success_at = now
            qq_channel.last_error = None
            session.add(qq_channel)
            session.commit()
        return {"accepted": False, "reason": "meta_event"}

    group_id = str(payload.get("group_id") or "").strip()
    if not group_id:
        return {"accepted": False, "reason": "not_group_event"}

    whitelist = parse_whitelist(get_setting(session, "qq_group_whitelist", ""))
    if whitelist and group_id not in whitelist:
        return {"accepted": False, "reason": "group_not_in_whitelist"}

    text = ""
    attachments: list[dict[str, str]] = []
    source_url = ""
    sender_name = ""

    if post_type == "message" and payload.get("message_type") == "group":
        sender = payload.get("sender") or {}
        sender_name = str(sender.get("card") or sender.get("nickname") or payload.get("user_id") or "群成员")
        text, attachments, source_url = parse_onebot_segments(
            payload.get("message"),
            str(payload.get("raw_message") or ""),
        )
    elif post_type == "notice" and payload.get("notice_type") in ("group_upload", "group_notice", "essence"):
        if payload.get("notice_type") == "group_upload":
            file_info = payload.get("file") or {}
            fname = str(file_info.get("name") or "群文件")
            text = f"[上传群文件: {fname}]"
            attachments.append({"name": fname, "url": str(file_info.get("url", "")), "kind": "file"})
            sender_name = str(payload.get("user_id") or "群成员")
        else:
            text = f"[群公告] {payload.get('content') or payload.get('text') or ''}".strip()
            sender_name = "群公告"
    else:
        return {"accepted": False, "reason": f"unsupported_post_type:{post_type}"}

    if not text and not attachments:
        return {"accepted": False, "reason": "empty_after_filter"}

    group_name = str(payload.get("group_name") or f"QQ群({group_id})")
    msg_id = str(payload.get("message_id") or f"{int(now.timestamp())}")
    ts_val = payload.get("time")
    msg_dt = datetime.fromtimestamp(int(ts_val)) if isinstance(ts_val, (int, float)) and ts_val > 0 else now

    buffered = group_buffer_manager.push_message(
        source_type="qq_group",
        group_id=group_id,
        group_name=group_name,
        message_id=msg_id,
        sender_name=sender_name,
        text=text,
        attachments=attachments,
        source_url=source_url,
        channel_id=qq_channel.id if qq_channel else None,
        school_tag=qq_channel.school_tag if qq_channel else "通用",
        timestamp=msg_dt,
    )

    if qq_channel:
        qq_channel.status = "ok"
        qq_channel.last_check_at = now
        qq_channel.last_success_at = now
        qq_channel.last_error = None
        session.add(qq_channel)
        session.commit()

    return {"accepted": buffered, "group_id": group_id}
