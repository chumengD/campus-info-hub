from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session, select
from app.database import get_session
from app.models import ReminderLog
from app.notifier.deadline_scheduler import check_and_send_deadline_reminders
from app.notifier.napcat_pusher import push_napcat_message
from app.pipeline.retention import purge_expired_unsaved_notices
from app.settings_store import get_all_settings, update_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, str]


@router.get("")
def read_settings(session: Session = Depends(get_session)):
    data = get_all_settings(session)
    recent_logs = session.exec(
        select(ReminderLog).order_by(ReminderLog.id.desc()).limit(15)
    ).all()
    return {
        "settings": data,
        "recent_reminders": [
            {
                "id": lg.id,
                "card_id": lg.card_id,
                "remind_type": lg.remind_type,
                "status": lg.status,
                "error_msg": lg.error_msg,
                "sent_at": lg.sent_at.isoformat() if lg.sent_at else None,
            }
            for lg in recent_logs
        ],
    }


@router.put("")
def save_settings(req: SettingsUpdateRequest, session: Session = Depends(get_session)):
    updated = update_settings(session, req.settings)
    purged = purge_expired_unsaved_notices(session)
    return {"ok": True, "settings": updated, "purged_count": purged}


@router.post("/test-qq")
async def test_qq_push(session: Session = Depends(get_session)):
    s = get_all_settings(session)
    ok, err = await push_napcat_message(
        napcat_http_url=s.get("napcat_http_url", ""),
        napcat_token=s.get("napcat_token", ""),
        target_id=s.get("remind_qq_target", ""),
        target_type=s.get("remind_target_type", "private"),
        message="✅【校园信息聚合助手】NapCat QQ 提醒通道连接测试成功！",
    )
    return {"ok": ok, "error": err}


@router.post("/check-reminders")
async def manual_check_reminders(session: Session = Depends(get_session)):
    sent = await check_and_send_deadline_reminders(session)
    return {"ok": True, "sent_count": sent}
