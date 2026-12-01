from datetime import datetime
from typing import Optional
from pydantic import NaiveDatetime
from sqlmodel import Field, SQLModel
from sqlalchemy import UniqueConstraint


def now_local() -> datetime:
    """Return naive local datetime for consistent local campus scheduling."""
    return datetime.now().replace(microsecond=0)


class SourceCategory(SQLModel, table=True):
    __tablename__ = "source_categories"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    sort_order: int = Field(default=0)
    created_at: NaiveDatetime = Field(default_factory=now_local)


class SourceChannel(SQLModel, table=True):
    __tablename__ = "source_channels"

    id: Optional[int] = Field(default=None, primary_key=True)
    # chaoxing | web | qq_group | wechat_group | wechat_mp | rss | manual
    source_type: str = Field(index=True)
    name: str
    # 杭电 | 深大 | 通用
    school_tag: str = Field(default="通用", index=True)
    enabled: bool = Field(default=True)
    config_json: str = Field(default="{}")
    # idle | ok | error | auth_expired | offline
    status: str = Field(default="idle")
    last_check_at: Optional[NaiveDatetime] = Field(default=None)
    last_success_at: Optional[NaiveDatetime] = Field(default=None)
    last_error: Optional[str] = Field(default=None)
    created_at: NaiveDatetime = Field(default_factory=now_local)


class RawMessage(SQLModel, table=True):
    __tablename__ = "raw_messages"
    __table_args__ = (
        UniqueConstraint("source_type", "external_id", name="uq_raw_source_external"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    channel_id: Optional[int] = Field(default=None, foreign_key="source_channels.id", index=True)
    source_type: str = Field(index=True)
    external_id: str = Field(index=True)
    title: str = Field(default="")
    raw_content: str
    # Clean sanitized HTML for comfortable reader rendering (tables, paragraphs, links)
    raw_html: str = Field(default="")
    sender_name: str = Field(default="")
    source_url: str = Field(default="")
    # JSON list of {"name": str, "url": str, "kind": "file"|"image"}
    attachments_json: str = Field(default="[]")
    published_at: Optional[NaiveDatetime] = Field(default=None)
    collected_at: NaiveDatetime = Field(default_factory=now_local, index=True)
    # Marks expired items whose card was auto-purged so scrapers won't re-ingest old URLs
    is_purged: bool = Field(default=False)


class NoticeCard(SQLModel, table=True):
    __tablename__ = "notice_cards"

    id: Optional[int] = Field(default=None, primary_key=True)
    raw_message_id: int = Field(foreign_key="raw_messages.id", index=True)
    channel_id: Optional[int] = Field(default=None, foreign_key="source_channels.id", index=True)
    channel_name: str = Field(default="")
    school_tag: str = Field(default="通用", index=True)
    source_type: str = Field(index=True)

    # actionable (需用户处理的事项) | announcement (单纯公示/结果声明)
    notice_type: str = Field(default="actionable", index=True)

    title: str
    summary: str
    # 作业 | 考试 | 教务 | 竞赛 | 讲座活动 | 奖助评优 | 其他
    category: str = Field(default="其他", index=True)
    target_audience: str = Field(default="")
    action_required: str = Field(default="")

    # JSON list of {"type": "报名截止"|"材料提交"|"考试/活动时间", "time": ISO|null, "raw_text": str, "is_uncertain": bool}
    deadlines_json: str = Field(default="[]")
    primary_deadline: Optional[NaiveDatetime] = Field(default=None, index=True)
    has_uncertain_time: bool = Field(default=False)

    # unread (未读) | read (已读) | done (已处理) | saved (已保存，永久保留不自动清除)
    status: str = Field(default="unread", index=True)
    is_starred: bool = Field(default=False, index=True)
    manual_edited: bool = Field(default=False)

    published_at: Optional[NaiveDatetime] = Field(default=None, index=True)
    # Represents collection timestamp for retention calculation
    created_at: NaiveDatetime = Field(default_factory=now_local, index=True)
    updated_at: NaiveDatetime = Field(default_factory=now_local)


class CardRelation(SQLModel, table=True):
    __tablename__ = "card_relations"

    id: Optional[int] = Field(default=None, primary_key=True)
    new_card_id: int = Field(foreign_key="notice_cards.id", index=True)
    related_card_id: int = Field(foreign_key="notice_cards.id", index=True)
    # duplicate_candidate | update_candidate
    relation_type: str = Field(index=True)
    similarity_score: float = Field(default=0.0)
    diff_note: str = Field(default="")
    suggested_deadline: Optional[NaiveDatetime] = Field(default=None)
    # pending | merged | applied_update | dismissed
    resolution: str = Field(default="pending", index=True)
    created_at: NaiveDatetime = Field(default_factory=now_local)


class ReminderLog(SQLModel, table=True):
    __tablename__ = "reminder_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    card_id: int = Field(foreign_key="notice_cards.id", index=True)
    remind_key: str = Field(unique=True, index=True)
    remind_type: str
    message_sent: str
    status: str = Field(default="sent")
    error_msg: str = Field(default="")
    sent_at: NaiveDatetime = Field(default_factory=now_local)


class AppSetting(SQLModel, table=True):
    __tablename__ = "app_settings"

    key: str = Field(primary_key=True)
    value: str = Field(default="")
    updated_at: NaiveDatetime = Field(default_factory=now_local)
