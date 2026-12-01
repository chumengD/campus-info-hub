import hashlib
import json
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel
from sqlmodel import Session, select
from app.models import NoticeCard, RawMessage, SourceChannel, now_local
from app.notifier.napcat_pusher import notify_update_candidate_if_needed
from app.pipeline.dedup_detector import detect_and_save_relations
from app.pipeline.llm_extractor import DeadlineNode, extract_notice
from app.pipeline.notice_classifier import classify_notice_by_keywords
from app.settings_store import get_all_settings


class IngestOutcome(BaseModel):
    status: str  # created | duplicate_raw | skipped_noise
    raw_message_id: Optional[int] = None
    card_id: Optional[int] = None
    relations_found: int = 0


def compute_primary_deadline(
    deadlines: list[DeadlineNode],
    ref_time: datetime,
) -> tuple[Optional[datetime], bool]:
    parsed_dts: list[datetime] = []
    has_uncertain = False

    for d in deadlines:
        if d.is_uncertain or not d.time:
            if d.is_uncertain:
                has_uncertain = True
            continue
        try:
            dt = datetime.fromisoformat(d.time.replace("Z", ""))
            if dt.tzinfo is not None:
                dt = dt.replace(tzinfo=None)
            parsed_dts.append(dt)
        except ValueError:
            has_uncertain = True

    if not parsed_dts:
        return None, has_uncertain

    future_dts = sorted([dt for dt in parsed_dts if dt >= ref_time])
    if future_dts:
        return future_dts[0], has_uncertain

    return sorted(parsed_dts)[-1], has_uncertain


def make_external_id(source_type: str, raw_key: str) -> str:
    cleaned = (raw_key or "").strip()
    if len(cleaned) <= 180 and cleaned:
        return cleaned
    return hashlib.sha256(f"{source_type}:{cleaned}".encode("utf-8")).hexdigest()[:40]


async def ingest_item(
    session: Session,
    *,
    source_type: str,
    external_id: str,
    title: str = "",
    raw_content: str,
    raw_html: str = "",
    channel_id: Optional[int] = None,
    channel_name: str = "",
    school_tag: str = "通用",
    sender_name: str = "",
    source_url: str = "",
    attachments: Optional[list[dict[str, Any]]] = None,
    published_at: Optional[datetime] = None,
    ref_time: Optional[datetime] = None,
) -> IngestOutcome:
    now = ref_time or now_local()
    ext_id = make_external_id(source_type, external_id or f"{title}:{raw_content[:200]}")

    existing = session.exec(
        select(RawMessage)
        .where(RawMessage.source_type == source_type)
        .where(RawMessage.external_id == ext_id)
    ).first()
    if existing:
        existing_card = session.exec(
            select(NoticeCard).where(NoticeCard.raw_message_id == existing.id)
        ).first()
        return IngestOutcome(
            status="duplicate_raw",
            raw_message_id=existing.id,
            card_id=existing_card.id if existing_card else None,
        )

    if channel_id and not channel_name:
        ch = session.get(SourceChannel, channel_id)
        if ch:
            channel_name = ch.name
            if school_tag == "通用" and ch.school_tag:
                school_tag = ch.school_tag

    # Keep published_at strictly as the source's original publish time (None if unknown), separate from collected_at!
    raw_msg = RawMessage(
        channel_id=channel_id,
        source_type=source_type,
        external_id=ext_id,
        title=title.strip(),
        raw_content=raw_content.strip(),
        raw_html=raw_html,
        sender_name=sender_name.strip(),
        source_url=source_url.strip(),
        attachments_json=json.dumps(attachments or [], ensure_ascii=False),
        published_at=published_at,
        collected_at=now,
    )
    session.add(raw_msg)
    session.commit()
    session.refresh(raw_msg)

    settings = get_all_settings(session)
    # Step 1: Saved keywords rule-first check (announcement vs actionable; None -> delegate to AI)
    preset_type = classify_notice_by_keywords(
        title=title,
        content=raw_content,
        announcement_kws_raw=settings.get("announcement_keywords", ""),
        actionable_kws_raw=settings.get("actionable_keywords", ""),
    )

    extraction = await extract_notice(
        source_type=source_type,
        title=title,
        content=raw_content,
        llm_base_url=settings.get("llm_base_url", ""),
        llm_api_key=settings.get("llm_api_key", ""),
        llm_model=settings.get("llm_model", ""),
        preset_notice_type=preset_type,
        ref_time=now,
    )

    if not extraction.is_valid_notice:
        return IngestOutcome(status="skipped_noise", raw_message_id=raw_msg.id)

    if extraction.notice_type == "announcement":
        primary_dl, has_uncertain = None, False
        deadlines_serialized = []
    else:
        primary_dl, has_uncertain = compute_primary_deadline(extraction.deadlines, now)
        deadlines_serialized = [d.model_dump() for d in extraction.deadlines]

    card = NoticeCard(
        raw_message_id=raw_msg.id or 0,
        channel_id=channel_id,
        channel_name=channel_name or source_type,
        school_tag=school_tag or "通用",
        source_type=source_type,
        notice_type=extraction.notice_type,
        title=extraction.title or title or "校园通知",
        summary=extraction.summary or raw_content[:160],
        category=extraction.category,
        target_audience=extraction.target_audience,
        action_required=extraction.action_required,
        deadlines_json=json.dumps(deadlines_serialized, ensure_ascii=False),
        primary_deadline=primary_dl,
        has_uncertain_time=has_uncertain,
        status="unread",
        is_starred=False,
        manual_edited=False,
        published_at=published_at,
        created_at=now,
        updated_at=now,
    )
    session.add(card)
    session.commit()
    session.refresh(card)

    relations = await detect_and_save_relations(
        session,
        card,
        llm_base_url=settings.get("llm_base_url", ""),
        llm_api_key=settings.get("llm_api_key", ""),
        llm_model=settings.get("llm_model", ""),
    )
    for rel in relations:
        await notify_update_candidate_if_needed(session, rel, card)

    return IngestOutcome(
        status="created",
        raw_message_id=raw_msg.id,
        card_id=card.id,
        relations_found=len(relations),
    )
