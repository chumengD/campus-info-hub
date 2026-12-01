import json
from datetime import datetime, timedelta
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import delete, func, or_
from sqlmodel import Session, select
from app.database import get_session
from app.models import CardRelation, NoticeCard, RawMessage, ReminderLog, now_local

router = APIRouter(prefix="/api/cards", tags=["cards"])

VALID_STATUSES = {"unread", "read", "done", "saved"}


class CardPatchRequest(BaseModel):
    status: Optional[str] = None  # unread | read | done | saved
    notice_type: Optional[str] = None  # actionable | announcement
    title: Optional[str] = None
    summary: Optional[str] = None
    category: Optional[str] = None
    target_audience: Optional[str] = None
    action_required: Optional[str] = None
    primary_deadline: Optional[str] = None  # ISO or "" to clear
    deadlines: Optional[list[dict[str, Any]]] = None


class RelationResolveRequest(BaseModel):
    # merge_duplicate | apply_update | dismiss
    action: str


def _parse_iso_naive(val: Optional[str]) -> Optional[datetime]:
    if not val or not val.strip():
        return None
    s = val.strip().replace("Z", "")
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                if fmt == "%Y-%m-%d":
                    dt = dt.replace(hour=23, minute=59)
                return dt
            except ValueError:
                continue
    return None


def _remove_card_record(session: Session, card: NoticeCard) -> None:
    cid = card.id
    raw_id = card.raw_message_id
    if cid is not None:
        session.exec(
            delete(CardRelation).where(
                or_(CardRelation.new_card_id == cid, CardRelation.related_card_id == cid)
            )
        )
        session.exec(delete(ReminderLog).where(ReminderLog.card_id == cid))
        session.delete(card)
    if raw_id:
        rm = session.get(RawMessage, raw_id)
        if rm:
            rm.raw_content = ""
            rm.raw_html = ""
            rm.is_purged = True
            session.add(rm)


def _serialize_card(
    card: NoticeCard,
    relations_map: dict[int, list[dict[str, Any]]],
    raw_meta_map: Optional[dict[int, tuple[Optional[datetime], str]]] = None,
) -> dict[str, Any]:
    try:
        deadlines = json.loads(card.deadlines_json or "[]")
    except Exception:
        deadlines = []

    raw_meta = raw_meta_map.get(card.raw_message_id) if raw_meta_map else None
    collected_dt = raw_meta[0] if (raw_meta and raw_meta[0]) else card.created_at
    source_url = raw_meta[1] if raw_meta else ""

    return {
        "id": card.id,
        "raw_message_id": card.raw_message_id,
        "channel_id": card.channel_id,
        "channel_name": card.channel_name,
        "school_tag": card.school_tag,
        "source_type": card.source_type,
        "source_url": source_url,
        "notice_type": card.notice_type or "actionable",
        "title": card.title,
        "summary": card.summary,
        "category": card.category,
        "target_audience": card.target_audience,
        "action_required": card.action_required,
        "deadlines": deadlines,
        "primary_deadline": card.primary_deadline.isoformat() if card.primary_deadline else None,
        "has_uncertain_time": card.has_uncertain_time,
        "status": card.status if card.status in VALID_STATUSES else "unread",
        "manual_edited": card.manual_edited,
        "published_at": card.published_at.isoformat() if card.published_at else None,
        "collected_at": collected_dt.isoformat() if collected_dt else None,
        "created_at": card.created_at.isoformat() if card.created_at else None,
        "updated_at": card.updated_at.isoformat() if card.updated_at else None,
        "relations": relations_map.get(card.id or 0, []),
    }


def _build_relations_map(
    session: Session,
    card_ids: list[int],
) -> dict[int, list[dict[str, Any]]]:
    if not card_ids:
        return {}

    rels = session.exec(
        select(CardRelation).where(
            or_(
                CardRelation.new_card_id.in_(card_ids),
                CardRelation.related_card_id.in_(card_ids),
            )
        )
    ).all()
    if not rels:
        return {}

    involved_ids = set()
    for r in rels:
        involved_ids.add(r.new_card_id)
        involved_ids.add(r.related_card_id)

    peer_cards = {
        c.id: c
        for c in session.exec(select(NoticeCard).where(NoticeCard.id.in_(list(involved_ids)))).all()
        if c.id is not None
    }

    out: dict[int, list[dict[str, Any]]] = {}
    for r in rels:
        for owner_id, peer_id, role in (
            (r.new_card_id, r.related_card_id, "newer"),
            (r.related_card_id, r.new_card_id, "older"),
        ):
            if owner_id not in card_ids:
                continue
            peer = peer_cards.get(peer_id)
            out.setdefault(owner_id, []).append(
                {
                    "id": r.id,
                    "relation_type": r.relation_type,
                    "role": role,
                    "similarity_score": r.similarity_score,
                    "diff_note": r.diff_note,
                    "suggested_deadline": r.suggested_deadline.isoformat() if r.suggested_deadline else None,
                    "resolution": r.resolution,
                    "peer_card": {
                        "id": peer.id,
                        "title": peer.title,
                        "summary": peer.summary,
                        "channel_name": peer.channel_name,
                        "school_tag": peer.school_tag,
                        "source_type": peer.source_type,
                        "primary_deadline": peer.primary_deadline.isoformat() if peer.primary_deadline else None,
                        "status": peer.status,
                    }
                    if peer
                    else None,
                }
            )
    return out


@router.get("/stats")
def get_card_stats(session: Session = Depends(get_session)):
    now = now_local()
    horizon_48h = now + timedelta(hours=48)
    all_cards = session.exec(select(NoticeCard)).all()

    actionable_count = sum(1 for c in all_cards if (c.notice_type or "actionable") == "actionable")
    announcement_count = sum(1 for c in all_cards if c.notice_type == "announcement")
    unread_count = sum(1 for c in all_cards if c.status == "unread")
    read_count = sum(1 for c in all_cards if c.status == "read")
    done_count = sum(1 for c in all_cards if c.status == "done")
    saved_count = sum(1 for c in all_cards if c.status == "saved")

    urgent_48h_count = sum(
        1
        for c in all_cards
        if c.status != "done"
        and (c.notice_type or "actionable") == "actionable"
        and c.primary_deadline is not None
        and now <= c.primary_deadline <= horizon_48h
    )
    ddl_total_count = sum(
        1
        for c in all_cards
        if c.status != "done"
        and (c.notice_type or "actionable") == "actionable"
        and (c.primary_deadline is not None or c.has_uncertain_time)
    )
    pending_rels = session.exec(
        select(CardRelation).where(CardRelation.resolution == "pending")
    ).all()

    return {
        "total_active": len(all_cards),
        "actionable_count": actionable_count,
        "announcement_count": announcement_count,
        "unread_count": unread_count,
        "read_count": read_count,
        "done_count": done_count,
        "saved_count": saved_count,
        "urgent_48h_count": urgent_48h_count,
        "ddl_total_count": ddl_total_count,
        "pending_relations_count": len(pending_rels),
    }


@router.get("")
def list_cards(
    view: str = Query(default="actionable"),  # actionable | ddl | announcement | all
    source_type: str = Query(default=""),
    school_tag: str = Query(default=""),
    category: str = Query(default=""),
    status: str = Query(default=""),  # unread | read | done | saved
    has_pending_relation: bool = Query(default=False),
    q: str = Query(default=""),
    limit: int = Query(default=150, le=500),
    session: Session = Depends(get_session),
):
    stmt = select(NoticeCard)

    if status:
        statuses = [s.strip() for s in status.split(",") if s.strip()]
        stmt = stmt.where(NoticeCard.status.in_(statuses))

    if view == "actionable":
        stmt = stmt.where(NoticeCard.notice_type != "announcement")
    elif view == "announcement":
        stmt = stmt.where(NoticeCard.notice_type == "announcement")
    elif view == "ddl":
        stmt = stmt.where(NoticeCard.notice_type != "announcement").where(
            or_(
                NoticeCard.primary_deadline.is_not(None),
                NoticeCard.has_uncertain_time == True,  # noqa: E712
            )
        )

    if source_type:
        types = [t.strip() for t in source_type.split(",") if t.strip()]
        stmt = stmt.where(NoticeCard.source_type.in_(types))

    if school_tag:
        schools = [s.strip() for s in school_tag.split(",") if s.strip()]
        stmt = stmt.where(NoticeCard.school_tag.in_(schools))

    if category:
        cats = [c.strip() for c in category.split(",") if c.strip()]
        stmt = stmt.where(NoticeCard.category.in_(cats))

    if q and q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                NoticeCard.title.like(kw),
                NoticeCard.summary.like(kw),
                NoticeCard.channel_name.like(kw),
                NoticeCard.target_audience.like(kw),
            )
        )

    if view == "ddl":
        stmt = stmt.order_by(NoticeCard.primary_deadline.is_(None), NoticeCard.primary_deadline.asc())
    else:
        stmt = stmt.order_by(
            func.coalesce(NoticeCard.published_at, NoticeCard.created_at).desc(),
            NoticeCard.id.desc(),
        )

    cards = session.exec(stmt.limit(limit)).all()
    card_ids = [c.id for c in cards if c.id is not None]
    raw_ids = list({c.raw_message_id for c in cards if c.raw_message_id})
    raw_meta_map: dict[int, tuple[Optional[datetime], str]] = {}
    if raw_ids:
        for r_id, c_at, s_url in session.exec(
            select(RawMessage.id, RawMessage.collected_at, RawMessage.source_url).where(
                RawMessage.id.in_(raw_ids)
            )
        ).all():
            if r_id is not None:
                raw_meta_map[r_id] = (c_at, s_url or "")

    rel_map = _build_relations_map(session, card_ids)

    if has_pending_relation:
        cards = [
            c
            for c in cards
            if any(r["resolution"] == "pending" for r in rel_map.get(c.id or 0, []))
        ]

    return {"items": [_serialize_card(c, rel_map, raw_meta_map) for c in cards]}


@router.get("/{card_id}")
def get_card_detail(card_id: int, session: Session = Depends(get_session)):
    card = session.get(NoticeCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="事项卡片不存在")

    raw = session.get(RawMessage, card.raw_message_id)
    rel_map = _build_relations_map(session, [card_id])
    raw_meta_map = (
        {raw.id: (raw.collected_at, raw.source_url or "")} if raw and raw.id else {}
    )
    data = _serialize_card(card, rel_map, raw_meta_map)

    if raw:
        try:
            atts = json.loads(raw.attachments_json or "[]")
        except Exception:
            atts = []
        data["raw_message"] = {
            "id": raw.id,
            "external_id": raw.external_id,
            "title": raw.title,
            "raw_content": raw.raw_content,
            "raw_html": raw.raw_html or "",
            "sender_name": raw.sender_name,
            "source_url": raw.source_url,
            "attachments": atts,
            "published_at": raw.published_at.isoformat() if raw.published_at else None,
            "collected_at": raw.collected_at.isoformat() if raw.collected_at else None,
        }
    else:
        data["raw_message"] = None

    return data


@router.patch("/{card_id}")
def patch_card(
    card_id: int,
    req: CardPatchRequest,
    session: Session = Depends(get_session),
):
    card = session.get(NoticeCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="事项卡片不存在")

    if req.status is not None and req.status in VALID_STATUSES:
        card.status = req.status
        card.is_starred = req.status == "saved"
    if req.notice_type in ("actionable", "announcement"):
        card.notice_type = req.notice_type
        if req.notice_type == "announcement" and req.primary_deadline is None:
            card.primary_deadline = None
            card.has_uncertain_time = False
        card.manual_edited = True
    if req.title is not None:
        card.title = req.title.strip() or card.title
        card.manual_edited = True
    if req.summary is not None:
        card.summary = req.summary.strip()
        card.manual_edited = True
    if req.category is not None:
        card.category = req.category
        card.manual_edited = True
    if req.target_audience is not None:
        card.target_audience = req.target_audience.strip()
        card.manual_edited = True
    if req.action_required is not None:
        card.action_required = req.action_required.strip()
        card.manual_edited = True

    if req.primary_deadline is not None:
        parsed_dl = _parse_iso_naive(req.primary_deadline)
        card.primary_deadline = parsed_dl
        card.has_uncertain_time = False if parsed_dl else card.has_uncertain_time
        card.manual_edited = True

    if req.deadlines is not None:
        card.deadlines_json = json.dumps(req.deadlines, ensure_ascii=False)
        card.manual_edited = True

    card.updated_at = now_local()
    session.add(card)
    session.commit()
    session.refresh(card)
    rel_map = _build_relations_map(session, [card_id])
    return _serialize_card(card, rel_map)


@router.delete("/{card_id}")
def delete_card(card_id: int, session: Session = Depends(get_session)):
    card = session.get(NoticeCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="事项卡片不存在")
    _remove_card_record(session, card)
    session.commit()
    return {"ok": True, "deleted_id": card_id}


@router.post("/relations/{relation_id}/resolve")
def resolve_card_relation(
    relation_id: int,
    req: RelationResolveRequest,
    session: Session = Depends(get_session),
):
    rel = session.get(CardRelation, relation_id)
    if not rel:
        raise HTTPException(status_code=404, detail="关联记录不存在")

    new_card = session.get(NoticeCard, rel.new_card_id)
    old_card = session.get(NoticeCard, rel.related_card_id)
    now = now_local()

    if req.action == "merge_duplicate":
        if new_card:
            _remove_card_record(session, new_card)
        else:
            rel.resolution = "merged"
            session.add(rel)
        session.commit()
        return {"ok": True, "resolution": "merged"}

    if req.action == "apply_update":
        if old_card and new_card:
            if new_card.primary_deadline:
                old_card.primary_deadline = new_card.primary_deadline
                old_card.deadlines_json = new_card.deadlines_json
                old_card.has_uncertain_time = new_card.has_uncertain_time
            old_card.summary = f"{old_card.summary}\n【后续变更 ({new_card.channel_name})】{new_card.summary}"[:500]
            old_card.manual_edited = True
            old_card.updated_at = now
            session.add(old_card)
        rel.resolution = "applied_update"
    elif req.action == "dismiss":
        rel.resolution = "dismissed"
    else:
        raise HTTPException(status_code=400, detail=f"不支持的操作: {req.action}")

    session.add(rel)
    session.commit()
    return {"ok": True, "resolution": rel.resolution}
