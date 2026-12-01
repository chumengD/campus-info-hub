from datetime import timedelta
from sqlalchemy import or_
from sqlmodel import Session, delete, select
from app.models import CardRelation, NoticeCard, RawMessage, ReminderLog, now_local
from app.settings_store import get_setting


def purge_expired_unsaved_notices(session: Session) -> int:
    """
    Auto-cleanup policy:
    Notices whose status is NOT 'saved' are automatically cleared once
    (now - collected_at) exceeds `retention_days` (default 180 days = half a year).
    """
    raw_days = get_setting(session, "retention_days", "180").strip()
    try:
        days = int(raw_days)
    except ValueError:
        days = 180

    if days <= 0:
        return 0

    cutoff = now_local() - timedelta(days=days)

    # Match cards where status != 'saved' and collection time <= cutoff
    expired_cards = session.exec(
        select(NoticeCard)
        .join(RawMessage, NoticeCard.raw_message_id == RawMessage.id, isouter=True)
        .where(NoticeCard.status != "saved")
        .where(
            or_(
                RawMessage.collected_at <= cutoff,
                NoticeCard.created_at <= cutoff,
            )
        )
    ).all()

    if not expired_cards:
        return 0

    expired_ids = [c.id for c in expired_cards if c.id is not None]
    raw_ids = [c.raw_message_id for c in expired_cards if c.raw_message_id]

    if expired_ids:
        session.exec(
            delete(CardRelation).where(
                or_(
                    CardRelation.new_card_id.in_(expired_ids),
                    CardRelation.related_card_id.in_(expired_ids),
                )
            )
        )
        session.exec(delete(ReminderLog).where(ReminderLog.card_id.in_(expired_ids)))
        session.exec(delete(NoticeCard).where(NoticeCard.id.in_(expired_ids)))

    # Clear bulky raw body while keeping lightweight (source_type, external_id) tombstone so old web URLs aren't re-scraped
    if raw_ids:
        for rm in session.exec(select(RawMessage).where(RawMessage.id.in_(raw_ids))).all():
            rm.raw_content = ""
            rm.raw_html = ""
            rm.is_purged = True
            session.add(rm)

    session.commit()
    return len(expired_ids)
