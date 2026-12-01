import json
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import update
from sqlmodel import Session, select
from app.collectors.dingtalk_adapter import poll_local_dingtalk
from app.collectors.rss_poller import sync_rss_channel
from app.collectors.web_scraper import sync_web_channel
from app.collectors.weflow_adapter import poll_local_weflow
from app.database import get_session
from app.models import NoticeCard, SourceCategory, SourceChannel
from app.pipeline.group_buffer import group_buffer_manager

router = APIRouter(prefix="/api/sources", tags=["sources"])


class CategoryCreateRequest(BaseModel):
    name: str


class CategoryPatchRequest(BaseModel):
    name: str


class SourceCreateRequest(BaseModel):
    source_type: str = "web"  # web | rss
    name: str
    school_tag: str = "通用"
    enabled: bool = True
    config: dict[str, Any] = {}


class SourcePatchRequest(BaseModel):
    name: Optional[str] = None
    school_tag: Optional[str] = None
    enabled: Optional[bool] = None
    config: Optional[dict[str, Any]] = None


class BatchToggleRequest(BaseModel):
    school_tag: str
    enabled: bool


class SyncGroupRequest(BaseModel):
    school_tag: str


def _ensure_category(session: Session, cat_name: str) -> SourceCategory:
    cleaned = cat_name.strip() or "通用"
    existing = session.exec(select(SourceCategory).where(SourceCategory.name == cleaned)).first()
    if existing:
        return existing
    count = len(session.exec(select(SourceCategory)).all())
    cat = SourceCategory(name=cleaned, sort_order=count)
    session.add(cat)
    session.commit()
    session.refresh(cat)
    return cat


def _serialize_source(ch: SourceChannel) -> dict[str, Any]:
    try:
        cfg = json.loads(ch.config_json or "{}")
    except Exception:
        cfg = {}
    return {
        "id": ch.id,
        "source_type": ch.source_type,
        "name": ch.name,
        "school_tag": ch.school_tag,
        "enabled": ch.enabled,
        "config": cfg,
        "status": ch.status,
        "last_check_at": ch.last_check_at.isoformat() if ch.last_check_at else None,
        "last_success_at": ch.last_success_at.isoformat() if ch.last_success_at else None,
        "last_error": ch.last_error,
        "created_at": ch.created_at.isoformat() if ch.created_at else None,
    }


@router.get("")
def list_sources(session: Session = Depends(get_session)):
    cats = session.exec(select(SourceCategory).order_by(SourceCategory.sort_order.asc(), SourceCategory.id.asc())).all()
    channels = session.exec(select(SourceChannel).order_by(SourceChannel.id.asc())).all()

    # Auto-heal if any channel holds an unregistered category tag
    known_names = {c.name for c in cats}
    for ch in channels:
        if ch.school_tag and ch.school_tag not in known_names:
            new_cat = _ensure_category(session, ch.school_tag)
            cats.append(new_cat)
            known_names.add(new_cat.name)

    return {
        "categories": [{"id": c.id, "name": c.name, "sort_order": c.sort_order} for c in cats],
        "items": [_serialize_source(c) for c in channels],
        "group_buffer_pending": group_buffer_manager.pending_count(),
    }


@router.post("/categories")
def create_category(req: CategoryCreateRequest, session: Session = Depends(get_session)):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="分类名称不能为空")
    dup = session.exec(select(SourceCategory).where(SourceCategory.name == name)).first()
    if dup:
        raise HTTPException(status_code=400, detail="该分类名称已存在")
    count = len(session.exec(select(SourceCategory)).all())
    cat = SourceCategory(name=name, sort_order=count)
    session.add(cat)
    session.commit()
    session.refresh(cat)
    return {"id": cat.id, "name": cat.name, "sort_order": cat.sort_order}


@router.patch("/categories/{category_id}")
def rename_category(
    category_id: int,
    req: CategoryPatchRequest,
    session: Session = Depends(get_session),
):
    cat = session.get(SourceCategory, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="分类不存在")
    new_name = req.name.strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="分类名称不能为空")
    if new_name != cat.name:
        dup = session.exec(select(SourceCategory).where(SourceCategory.name == new_name)).first()
        if dup:
            raise HTTPException(status_code=400, detail="目标分类名称已存在")
        old_name = cat.name
        cat.name = new_name
        session.add(cat)
        # Cascade category rename to channels and notice cards
        session.exec(
            update(SourceChannel)
            .where(SourceChannel.school_tag == old_name)
            .values(school_tag=new_name)
        )
        session.exec(
            update(NoticeCard)
            .where(NoticeCard.school_tag == old_name)
            .values(school_tag=new_name)
        )
        session.commit()
        session.refresh(cat)
    return {"id": cat.id, "name": cat.name, "sort_order": cat.sort_order}


@router.delete("/categories/{category_id}")
def delete_category(
    category_id: int,
    delete_sources: bool = Query(default=False),
    session: Session = Depends(get_session),
):
    cat = session.get(SourceCategory, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="分类不存在")

    target_name = cat.name
    channels = session.exec(
        select(SourceChannel).where(SourceChannel.school_tag == target_name)
    ).all()

    if delete_sources:
        for ch in channels:
            if ch.source_type in ("chaoxing", "qq_group", "wechat_group", "dingtalk"):
                fallback = _ensure_category(session, "通用")
                ch.school_tag = fallback.name
                session.add(ch)
            else:
                session.delete(ch)
    elif channels:
        # Move remaining channels into '通用' (or another surviving category)
        other = session.exec(
            select(SourceCategory).where(SourceCategory.id != category_id)
        ).first()
        fallback_name = other.name if other else "未分类"
        if not other:
            _ensure_category(session, fallback_name)
        for ch in channels:
            ch.school_tag = fallback_name
            session.add(ch)
        session.exec(
            update(NoticeCard)
            .where(NoticeCard.school_tag == target_name)
            .values(school_tag=fallback_name)
        )

    session.delete(cat)
    session.commit()
    return {"ok": True}


@router.post("")
def create_source(req: SourceCreateRequest, session: Session = Depends(get_session)):
    if req.source_type not in ("web", "rss", "chaoxing", "qq_group", "wechat_group", "dingtalk"):
        raise HTTPException(status_code=400, detail="不支持的来源类型")
    tag = req.school_tag.strip() or "通用"
    _ensure_category(session, tag)
    ch = SourceChannel(
        source_type=req.source_type,
        name=req.name.strip(),
        school_tag=tag,
        enabled=req.enabled,
        config_json=json.dumps(req.config or {}, ensure_ascii=False),
        status="idle",
    )
    session.add(ch)
    session.commit()
    session.refresh(ch)
    return _serialize_source(ch)


@router.patch("/{channel_id}")
def update_source(
    channel_id: int,
    req: SourcePatchRequest,
    session: Session = Depends(get_session),
):
    ch = session.get(SourceChannel, channel_id)
    if not ch:
        raise HTTPException(status_code=404, detail="来源渠道不存在")

    card_updates: dict[str, Any] = {}
    if req.name is not None and req.name.strip():
        ch.name = req.name.strip()
        card_updates["channel_name"] = ch.name
    if req.school_tag is not None and req.school_tag.strip():
        new_tag = req.school_tag.strip()
        _ensure_category(session, new_tag)
        ch.school_tag = new_tag
        card_updates["school_tag"] = new_tag
    if req.enabled is not None:
        ch.enabled = req.enabled
    if req.config is not None:
        try:
            old_cfg = json.loads(ch.config_json or "{}")
        except Exception:
            old_cfg = {}
        old_cfg.update(req.config)
        ch.config_json = json.dumps(old_cfg, ensure_ascii=False)

    session.add(ch)
    if card_updates:
        session.exec(
            update(NoticeCard)
            .where(NoticeCard.channel_id == channel_id)
            .values(**card_updates)
        )
    session.commit()
    session.refresh(ch)
    return _serialize_source(ch)


@router.delete("/{channel_id}")
def delete_source(channel_id: int, session: Session = Depends(get_session)):
    ch = session.get(SourceChannel, channel_id)
    if not ch:
        raise HTTPException(status_code=404, detail="来源渠道不存在")
    if ch.source_type in ("chaoxing", "qq_group", "wechat_group", "dingtalk"):
        raise HTTPException(status_code=400, detail="系统内置消息通道不可删除，如不使用可将其关闭")
    session.exec(
        update(NoticeCard).where(NoticeCard.channel_id == channel_id).values(channel_id=None)
    )
    session.delete(ch)
    session.commit()
    return {"ok": True}


@router.post("/{channel_id}/sync")
async def trigger_source_sync(channel_id: int, session: Session = Depends(get_session)):
    ch = session.get(SourceChannel, channel_id)
    if not ch:
        raise HTTPException(status_code=404, detail="来源渠道不存在")

    if ch.source_type == "web":
        res = await sync_web_channel(session, ch)
        return {"channel": _serialize_source(ch), "result": res}
    if ch.source_type == "rss":
        res = await sync_rss_channel(session, ch)
        return {"channel": _serialize_source(ch), "result": res}
    if ch.source_type == "wechat_group":
        res = await poll_local_weflow(session)
        outcomes = await group_buffer_manager.flush_ready(session, force_all=True)
        session.refresh(ch)
        return {
            "channel": _serialize_source(ch),
            "result": {**res, "flushed_windows": len(outcomes)},
        }
    if ch.source_type == "dingtalk":
        res = await poll_local_dingtalk(session, force=True)
        session.refresh(ch)
        return {"channel": _serialize_source(ch), "result": res}

    outcomes = await group_buffer_manager.flush_ready(session, force_all=True)
    return {
        "channel": _serialize_source(ch),
        "result": {"ok": True, "note": "被动推送通道已刷新缓冲队列", "flushed_windows": len(outcomes)},
    }


@router.post("/sync-all")
async def trigger_sync_all(session: Session = Depends(get_session)):
    channels = session.exec(select(SourceChannel).where(SourceChannel.enabled == True)).all()  # noqa: E712
    results: list[dict[str, Any]] = []
    for ch in channels:
        if ch.source_type == "web":
            r = await sync_web_channel(session, ch)
            results.append({"id": ch.id, "name": ch.name, **r})
        elif ch.source_type == "rss":
            r = await sync_rss_channel(session, ch)
            results.append({"id": ch.id, "name": ch.name, **r})
        elif ch.source_type == "wechat_group":
            r = await poll_local_weflow(session)
            results.append({"id": ch.id, "name": ch.name, **r})
        elif ch.source_type == "dingtalk":
            r = await poll_local_dingtalk(session, force=True)
            results.append({"id": ch.id, "name": ch.name, **r})

    flushed = await group_buffer_manager.flush_ready(session, force_all=True)
    return {"ok": True, "results": results, "flushed_group_windows": len(flushed)}


@router.post("/batch-toggle")
def batch_toggle_school_sources(
    req: BatchToggleRequest,
    session: Session = Depends(get_session),
):
    channels = session.exec(
        select(SourceChannel).where(SourceChannel.school_tag == req.school_tag)
    ).all()
    for ch in channels:
        ch.enabled = req.enabled
        session.add(ch)
    session.commit()
    return {"ok": True, "updated": len(channels)}


@router.post("/sync-group")
async def sync_school_group(
    req: SyncGroupRequest,
    session: Session = Depends(get_session),
):
    channels = session.exec(
        select(SourceChannel)
        .where(SourceChannel.school_tag == req.school_tag)
        .where(SourceChannel.enabled == True)  # noqa: E712
    ).all()
    results: list[dict[str, Any]] = []
    for ch in channels:
        if ch.source_type == "web":
            r = await sync_web_channel(session, ch)
            results.append({"id": ch.id, "name": ch.name, **r})
        elif ch.source_type == "rss":
            r = await sync_rss_channel(session, ch)
            results.append({"id": ch.id, "name": ch.name, **r})
    return {"ok": True, "results": results}
