import base64
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from app.api.deps import verify_ingest_token
from app.collectors.dingtalk_adapter import (
    clean_dingtalk_ocr_text,
    ingest_dingtalk_items,
    parse_dingtalk_pane_lines,
    run_windows_ocr_on_image,
)
from app.collectors.napcat_adapter import handle_onebot_event
from app.collectors.web_scraper import fetch_single_article
from app.collectors.weflow_adapter import process_weflow_message
from app.database import get_session
from app.models import RawMessage, SourceChannel, now_local
from app.pipeline.group_buffer import group_buffer_manager
from app.pipeline.ingestor import ingest_item
from app.settings_store import get_all_settings, get_setting, parse_whitelist

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


class ManualIngestRequest(BaseModel):
    title: str = ""
    content: str = ""
    url: str = ""
    school_tag: str = "通用"
    source_name: str = "手动录入"


class ChaoxingCheckIdsRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)


class ChaoxingItem(BaseModel):
    external_id: str
    title: str
    content: str
    sender_name: str = "学习通知"
    source_url: str = ""
    published_at: Optional[str] = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class ChaoxingBatchRequest(BaseModel):
    items: list[ChaoxingItem] = Field(default_factory=list)


class ChaoxingHeartbeatRequest(BaseModel):
    status: str = "ok"  # ok | auth_expired | error
    error: Optional[str] = None
    checked_count: int = 0


class WeFlowPushRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(default_factory=list)


class DingTalkOcrImageRequest(BaseModel):
    image_base64: str = ""
    image_path: str = ""
    crop_right_pane: bool = True
    school_tag: str = ""
    source_name: str = ""


def _parse_opt_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    cleaned = val.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m-%d %H:%M"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if fmt == "%m-%d %H:%M":
                dt = dt.replace(year=now_local().year)
            return dt
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", ""))
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


@router.post("/manual")
async def manual_ingest(
    req: ManualIngestRequest,
    session: Session = Depends(get_session),
):
    title = req.title.strip()
    content = req.content.strip()
    raw_html = ""
    url = req.url.strip()
    attachments: list[dict[str, Any]] = []
    pub_dt = None

    if url and not content:
        try:
            art = await fetch_single_article(url)
            title = title or art.get("title", "")
            content = art.get("content", "")
            raw_html = art.get("html", "")
            attachments = art.get("attachments", [])
            pub_dt = art.get("published_at")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"抓取链接正文失败，请直接粘贴文字内容：{exc}")

    if not content and not title:
        raise HTTPException(status_code=400, detail="请至少填写通知正文或有效网页链接")

    source_type = "wechat_mp" if "mp.weixin.qq.com" in url else "manual"
    ext_key = url if url else f"manual:{now_local().isoformat()}:{title}:{content[:80]}"

    outcome = await ingest_item(
        session,
        source_type=source_type,
        external_id=ext_key,
        title=title,
        raw_content=content or title,
        raw_html=raw_html,
        channel_name=req.source_name or ("微信公众号链接" if source_type == "wechat_mp" else "手动录入"),
        school_tag=req.school_tag or "通用",
        source_url=url,
        attachments=attachments,
        published_at=pub_dt,
    )
    return outcome


@router.post("/chaoxing/check-ids", dependencies=[Depends(verify_ingest_token)])
def chaoxing_check_ids(
    req: ChaoxingCheckIdsRequest,
    session: Session = Depends(get_session),
):
    if not req.ids:
        return {"missing_ids": []}
    existing = set(
        session.exec(
            select(RawMessage.external_id)
            .where(RawMessage.source_type == "chaoxing")
            .where(RawMessage.external_id.in_(req.ids))
        ).all()
    )
    missing = [i for i in req.ids if i not in existing]
    return {"missing_ids": missing}


@router.post("/chaoxing/batch", dependencies=[Depends(verify_ingest_token)])
async def chaoxing_ingest_batch(
    req: ChaoxingBatchRequest,
    session: Session = Depends(get_session),
):
    ch = session.exec(select(SourceChannel).where(SourceChannel.source_type == "chaoxing")).first()
    now = now_local()
    created = 0
    duplicates = 0

    for item in req.items:
        outcome = await ingest_item(
            session,
            source_type="chaoxing",
            external_id=item.external_id,
            title=item.title,
            raw_content=item.content,
            channel_id=ch.id if ch else None,
            channel_name=ch.name if ch else "学习通收件箱",
            school_tag=ch.school_tag if ch else "通用",
            sender_name=item.sender_name,
            source_url=item.source_url,
            attachments=item.attachments,
            published_at=_parse_opt_dt(item.published_at),
        )
        if outcome.status == "created":
            created += 1
        elif outcome.status == "duplicate_raw":
            duplicates += 1

    if ch:
        ch.status = "ok"
        ch.last_check_at = now
        ch.last_success_at = now
        ch.last_error = None
        session.add(ch)
        session.commit()

    return {"ok": True, "created": created, "duplicates": duplicates}


@router.post("/chaoxing/heartbeat", dependencies=[Depends(verify_ingest_token)])
def chaoxing_heartbeat(
    req: ChaoxingHeartbeatRequest,
    session: Session = Depends(get_session),
):
    ch = session.exec(select(SourceChannel).where(SourceChannel.source_type == "chaoxing")).first()
    now = now_local()
    if ch:
        ch.last_check_at = now
        if req.status == "ok":
            ch.status = "ok"
            ch.last_success_at = now
            ch.last_error = None
        elif req.status == "auth_expired":
            ch.status = "auth_expired"
            ch.last_error = req.error or "学习通网页登录态已过期，请在 Edge 中重新登录 i.mooc.chaoxing.com"
        else:
            ch.status = "error"
            ch.last_error = (req.error or "扩展同步异常")[:300]
        session.add(ch)
        session.commit()
    return {"ok": True, "status": ch.status if ch else req.status}


@router.post("/onebot", dependencies=[Depends(verify_ingest_token)])
async def onebot_webhook(
    payload: dict[str, Any],
    flush_now: bool = Query(default=False),
    session: Session = Depends(get_session),
):
    result = handle_onebot_event(session, payload)
    flushed_cards = 0
    if flush_now and result.get("accepted"):
        silence = int(get_setting(session, "group_buffer_seconds", "120") or 120)
        outcomes = await group_buffer_manager.flush_ready(session, silence_seconds=silence, force_all=True)
        flushed_cards = sum(1 for o in outcomes if o.status == "created")
    return {**result, "flushed_cards": flushed_cards}


@router.post("/weflow", dependencies=[Depends(verify_ingest_token)])
async def weflow_push(
    req: WeFlowPushRequest,
    flush_now: bool = Query(default=False),
    session: Session = Depends(get_session),
):
    settings = get_all_settings(session)
    group_wl = parse_whitelist(settings.get("wechat_group_whitelist", ""))
    mp_wl = parse_whitelist(settings.get("wechat_mp_whitelist", ""))
    ch = session.exec(select(SourceChannel).where(SourceChannel.source_type == "wechat_group")).first()

    handled = 0
    mp_created = 0
    for msg in req.messages:
        res = await process_weflow_message(
            session,
            msg,
            group_whitelist=group_wl,
            mp_whitelist=mp_wl,
            channel=ch,
        )
        if res.get("handled"):
            handled += 1
            if res.get("kind") == "wechat_mp" and res.get("status") == "created":
                mp_created += 1

    now = now_local()
    if ch:
        ch.status = "ok"
        ch.last_check_at = now
        ch.last_success_at = now
        ch.last_error = None
        session.add(ch)
        session.commit()

    flushed_cards = 0
    if flush_now:
        outcomes = await group_buffer_manager.flush_ready(session, force_all=True)
        flushed_cards = sum(1 for o in outcomes if o.status == "created")

    return {"ok": True, "handled": handled, "mp_created": mp_created, "flushed_cards": flushed_cards}


@router.post("/flush-buffers")
async def flush_group_buffers(session: Session = Depends(get_session)):
    outcomes = await group_buffer_manager.flush_ready(session, force_all=True)
    created = [o.card_id for o in outcomes if o.status == "created" and o.card_id]
    return {"ok": True, "processed_windows": len(outcomes), "created_card_ids": created}


@router.post("/dingtalk", dependencies=[Depends(verify_ingest_token)])
async def dingtalk_push(
    payload: dict[str, Any],
    session: Session = Depends(get_session),
):
    ch = session.exec(select(SourceChannel).where(SourceChannel.source_type == "dingtalk")).first()
    items = payload.get("items")
    if not isinstance(items, list):
        # Support DingTalk custom Outgoing Robot webhook payload
        text_obj = payload.get("text") if isinstance(payload.get("text"), dict) else {}
        content = str(text_obj.get("content") or payload.get("content") or "").strip()
        if not content:
            return {"ok": True, "created": 0, "duplicates": 0, "skipped": 0, "total": 0}
        sender = str(payload.get("senderNick") or "钉钉机器人").strip()
        session_name = str(payload.get("conversationTitle") or "钉钉群通知").strip()
        ts_ms = payload.get("createAt")
        pub_iso = None
        if isinstance(ts_ms, (int, float)) and ts_ms > 0:
            ts_sec = ts_ms / 1000.0 if ts_ms > 1e12 else float(ts_ms)
            pub_iso = datetime.fromtimestamp(ts_sec).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")
        msg_id = str(payload.get("msgId") or "").strip()
        items = [
            {
                "external_id": f"dt:bot:{msg_id}" if msg_id else "",
                "session_name": session_name,
                "sender_name": sender,
                "title": str(payload.get("title") or "").strip(),
                "content": content,
                "published_at": pub_iso,
            }
        ]

    res = await ingest_dingtalk_items(
        session,
        items,
        channel=ch,
        school_tag_override=str(payload.get("school_tag") or ""),
        source_name_override=str(payload.get("source_name") or ""),
    )

    now = now_local()
    if ch:
        ch.status = "ok"
        ch.last_check_at = now
        ch.last_success_at = now
        ch.last_error = None
        session.add(ch)
        session.commit()

    return {"ok": True, **res}


@router.post("/dingtalk/ocr-image")
async def dingtalk_ocr_image(
    req: DingTalkOcrImageRequest,
    session: Session = Depends(get_session),
):
    tmp_file: Optional[Path] = None
    target_path = req.image_path.strip()

    if req.image_base64.strip():
        raw_b64 = req.image_base64.strip()
        suffix = ".png"
        if raw_b64.startswith("data:") and "," in raw_b64:
            header, raw_b64 = raw_b64.split(",", 1)
            if "jpeg" in header or "jpg" in header:
                suffix = ".jpg"
            elif "webp" in header:
                suffix = ".webp"
        try:
            img_bytes = base64.b64decode(raw_b64)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"截图 Base64 解码失败：{exc}")
        fd, tmp_name = tempfile.mkstemp(prefix="dt_upload_", suffix=suffix)
        os.close(fd)
        tmp_file = Path(tmp_name)
        tmp_file.write_bytes(img_bytes)
        target_path = str(tmp_file)

    if not target_path:
        raise HTTPException(status_code=400, detail="请提供钉钉截图或有效图片路径")

    try:
        ocr_lines = run_windows_ocr_on_image(target_path, crop_right_pane=req.crop_right_pane)
        items = parse_dingtalk_pane_lines(ocr_lines)
        if not items and ocr_lines:
            joined = "\n".join(clean_dingtalk_ocr_text(t) for _, _, t in ocr_lines).strip()
            if len(joined) >= 6:
                items = [
                    {
                        "session_name": req.source_name.strip() or "钉钉截图识别",
                        "sender_name": "钉钉通知",
                        "content": joined,
                    }
                ]
        if not items:
            raise HTTPException(status_code=400, detail="未能从截图中识别到有效的钉钉通知内容")

        ch = session.exec(select(SourceChannel).where(SourceChannel.source_type == "dingtalk")).first()
        res = await ingest_dingtalk_items(
            session,
            items,
            channel=ch,
            school_tag_override=req.school_tag,
            source_name_override=req.source_name,
        )
        now = now_local()
        if ch:
            ch.status = "ok"
            ch.last_check_at = now
            ch.last_success_at = now
            ch.last_error = None
            session.add(ch)
            session.commit()
        return {"ok": True, "extracted_count": len(items), **res, "items": items}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"钉钉截图识别失败：{exc}")
    finally:
        if tmp_file is not None:
            tmp_file.unlink(missing_ok=True)
