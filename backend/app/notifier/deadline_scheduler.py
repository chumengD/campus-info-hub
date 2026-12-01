import json
from datetime import timedelta
from sqlmodel import Session, select
from app.models import NoticeCard, ReminderLog, now_local
from app.notifier.napcat_pusher import push_napcat_message
from app.settings_store import get_all_settings


async def check_and_send_deadline_reminders(session: Session) -> int:
    settings = get_all_settings(session)
    target_id = settings.get("remind_qq_target", "").strip()
    if not target_id:
        return 0

    try:
        hours_list = sorted(
            [int(h) for h in json.loads(settings.get("remind_hours", "[24, 3]")) if int(h) > 0],
            reverse=True,
        )
    except Exception:
        hours_list = [24, 3]

    if not hours_list:
        return 0

    now = now_local()
    max_horizon = now + timedelta(hours=max(hours_list) + 1)

    stmt = (
        select(NoticeCard)
        .where(NoticeCard.status.in_(["unread", "read", "saved"]))
        .where(NoticeCard.primary_deadline.is_not(None))
        .where(NoticeCard.primary_deadline > now)
        .where(NoticeCard.primary_deadline <= max_horizon)
    )
    cards = session.exec(stmt).all()
    sent_count = 0

    for card in cards:
        if not card.id or not card.primary_deadline:
            continue
        remaining_hours = (card.primary_deadline - now).total_seconds() / 3600.0

        # Find the tightest threshold that remaining_hours has crossed into
        triggered_threshold = None
        for h in sorted(hours_list):
            if remaining_hours <= h:
                triggered_threshold = h
                break

        if triggered_threshold is None:
            continue

        dl_iso = card.primary_deadline.strftime("%Y-%m-%dT%H:%M")
        remind_key = f"ddl:{card.id}:{triggered_threshold}h:{dl_iso}"
        already = session.exec(select(ReminderLog).where(ReminderLog.remind_key == remind_key)).first()
        if already:
            continue

        rem_str = (
            f"{int(remaining_hours * 60)} 分钟"
            if remaining_hours < 1
            else f"约 {remaining_hours:.1f} 小时"
        )
        msg = (
            f"⏰【校园DDL临期提醒】({triggered_threshold}h内)\n"
            f"事项：{card.title}\n"
            f"截止：{card.primary_deadline.strftime('%Y-%m-%d %H:%M')}（剩余{rem_str}）\n"
            f"来源：[{card.school_tag}] {card.channel_name or card.source_type}\n"
            f"摘要：{card.summary[:120]}"
        )
        ok, err = await push_napcat_message(
            napcat_http_url=settings.get("napcat_http_url", ""),
            napcat_token=settings.get("napcat_token", ""),
            target_id=target_id,
            target_type=settings.get("remind_target_type", "private"),
            message=msg,
        )
        session.add(
            ReminderLog(
                card_id=card.id,
                remind_key=remind_key,
                remind_type=f"deadline_{triggered_threshold}h",
                message_sent=msg,
                status="sent" if ok else "failed",
                error_msg=err[:300],
                sent_at=now,
            )
        )
        session.commit()
        if ok:
            sent_count += 1

    return sent_count
