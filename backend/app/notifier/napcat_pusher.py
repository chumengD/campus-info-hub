import httpx
from sqlmodel import Session, select
from app.models import CardRelation, NoticeCard, ReminderLog, now_local
from app.settings_store import get_all_settings


async def push_napcat_message(
    *,
    napcat_http_url: str,
    napcat_token: str,
    target_id: str,
    target_type: str,
    message: str,
) -> tuple[bool, str]:
    if not target_id or not target_id.strip():
        return False, "未配置提醒接收 QQ 号或群号"

    base = (napcat_http_url or "http://127.0.0.1:3000").rstrip("/")
    headers = {"Content-Type": "application/json"}
    if napcat_token and napcat_token.strip():
        headers["Authorization"] = f"Bearer {napcat_token.strip()}"

    target_val: int | str = int(target_id.strip()) if target_id.strip().isdigit() else target_id.strip()
    if target_type == "group":
        endpoint = f"{base}/send_group_msg"
        payload = {"group_id": target_val, "message": message}
    else:
        endpoint = f"{base}/send_private_msg"
        payload = {"user_id": target_val, "message": message}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict) and data.get("status") in ("ok", None) and data.get("retcode", 0) == 0:
                return True, ""
            return False, f"NapCat 返回异常: {data}"
    except Exception as exc:
        return False, str(exc)


async def notify_update_candidate_if_needed(
    session: Session,
    relation: CardRelation,
    new_card: NoticeCard,
) -> None:
    if relation.relation_type != "update_candidate":
        return

    old_card = session.get(NoticeCard, relation.related_card_id)
    if not old_card:
        return
    # Alert if the original notice has not been marked done
    if old_card.status == "done":
        return

    settings = get_all_settings(session)
    target_id = settings.get("remind_qq_target", "").strip()
    if not target_id:
        return

    remind_key = f"change:{relation.new_card_id}:{relation.related_card_id}"
    exists = session.exec(select(ReminderLog).where(ReminderLog.remind_key == remind_key)).first()
    if exists:
        return

    msg = (
        f"⚠️【校园通知变更预警】\n"
        f"新通知：{new_card.title}\n"
        f"来源：{new_card.channel_name or new_card.source_type}\n"
        f"说明：{relation.diff_note}\n"
        f"请前往聚合看板核对是否更新待办截止时间。"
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
            card_id=new_card.id or 0,
            remind_key=remind_key,
            remind_type="change_detected",
            message_sent=msg,
            status="sent" if ok else "failed",
            error_msg=err[:300],
            sent_at=now_local(),
        )
    )
    session.commit()
