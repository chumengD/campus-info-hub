import json
from datetime import timedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlmodel import Session, select
from app.collectors.dingtalk_adapter import poll_local_dingtalk
from app.collectors.rss_poller import sync_rss_channel
from app.collectors.web_scraper import sync_web_channel
from app.collectors.weflow_adapter import poll_local_weflow
from app.database import engine
from app.models import SourceChannel, now_local
from app.notifier.deadline_scheduler import check_and_send_deadline_reminders
from app.pipeline.group_buffer import group_buffer_manager
from app.pipeline.retention import purge_expired_unsaved_notices
from app.settings_store import get_setting

scheduler = AsyncIOScheduler()


async def job_flush_group_buffers() -> None:
    with Session(engine) as session:
        try:
            silence = int(get_setting(session, "group_buffer_seconds", "120") or 120)
        except ValueError:
            silence = 120
        await group_buffer_manager.flush_ready(session, silence_seconds=silence, force_all=False)


async def job_poll_weflow() -> None:
    with Session(engine) as session:
        await poll_local_weflow(session)


async def job_poll_dingtalk() -> None:
    with Session(engine) as session:
        await poll_local_dingtalk(session)


async def job_check_due_channels_and_reminders() -> None:
    now = now_local()
    with Session(engine) as session:
        purge_expired_unsaved_notices(session)

        channels = session.exec(
            select(SourceChannel).where(SourceChannel.enabled == True)  # noqa: E712
        ).all()
        for ch in channels:
            if ch.source_type not in ("web", "rss"):
                continue
            try:
                cfg = json.loads(ch.config_json or "{}")
                interval_min = max(5, int(cfg.get("interval_minutes") or 60))
            except Exception:
                interval_min = 60

            is_due = ch.last_check_at is None or (now - ch.last_check_at) >= timedelta(minutes=interval_min)
            if not is_due:
                continue

            if ch.source_type == "web":
                await sync_web_channel(session, ch)
            elif ch.source_type == "rss":
                await sync_rss_channel(session, ch)

        await check_and_send_deadline_reminders(session)


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(job_flush_group_buffers, "interval", seconds=30, id="flush_groups", replace_existing=True)
    scheduler.add_job(job_poll_weflow, "interval", minutes=3, id="poll_weflow", replace_existing=True)
    scheduler.add_job(job_poll_dingtalk, "interval", minutes=3, id="poll_dingtalk", replace_existing=True)
    scheduler.add_job(
        job_check_due_channels_and_reminders,
        "interval",
        minutes=5,
        id="due_channels_and_reminders",
        replace_existing=True,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
