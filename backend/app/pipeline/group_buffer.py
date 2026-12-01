from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from sqlmodel import Session
from app.models import now_local
from app.pipeline.ingestor import IngestOutcome, ingest_item
from app.pipeline.llm_extractor import NOTICE_KEYWORDS, is_pure_chatter


@dataclass
class BufferedLine:
    message_id: str
    sender_name: str
    text: str
    timestamp: datetime
    attachments: list[dict[str, Any]] = field(default_factory=list)
    source_url: str = ""


@dataclass
class GroupWindowBuffer:
    source_type: str  # qq_group | wechat_group
    group_id: str
    group_name: str
    channel_id: Optional[int]
    school_tag: str
    first_at: datetime
    last_at: datetime
    lines: list[BufferedLine] = field(default_factory=list)


class GroupMessageBufferManager:
    """
    2-minute sliding silence window for QQ/WeChat groups:
    Coalesces consecutive messages from teachers/class reps and strips pure '收到/+1' noise.
    """

    def __init__(self) -> None:
        self._buffers: dict[tuple[str, str], GroupWindowBuffer] = {}

    def push_message(
        self,
        *,
        source_type: str,
        group_id: str,
        group_name: str,
        message_id: str,
        sender_name: str,
        text: str,
        attachments: Optional[list[dict[str, Any]]] = None,
        source_url: str = "",
        channel_id: Optional[int] = None,
        school_tag: str = "通用",
        timestamp: Optional[datetime] = None,
    ) -> bool:
        atts = attachments or []
        if is_pure_chatter(text) and not atts and not source_url:
            return False

        ts = timestamp or now_local()
        key = (source_type, group_id)
        buf = self._buffers.get(key)
        if buf is None:
            buf = GroupWindowBuffer(
                source_type=source_type,
                group_id=group_id,
                group_name=group_name or group_id,
                channel_id=channel_id,
                school_tag=school_tag,
                first_at=ts,
                last_at=ts,
            )
            self._buffers[key] = buf
        else:
            buf.last_at = ts
            if group_name:
                buf.group_name = group_name

        buf.lines.append(
            BufferedLine(
                message_id=message_id,
                sender_name=sender_name or "群成员",
                text=text.strip(),
                timestamp=ts,
                attachments=atts,
                source_url=source_url,
            )
        )
        return True

    def pending_count(self) -> int:
        return sum(len(b.lines) for b in self._buffers.values())

    async def flush_ready(
        self,
        session: Session,
        silence_seconds: int = 120,
        force_all: bool = False,
    ) -> list[IngestOutcome]:
        now = now_local()
        ready_keys: list[tuple[str, str]] = []
        for key, buf in self._buffers.items():
            idle_sec = (now - buf.last_at).total_seconds()
            total_span = (now - buf.first_at).total_seconds()
            if force_all or idle_sec >= silence_seconds or total_span >= silence_seconds * 2.5:
                ready_keys.append(key)

        outcomes: list[IngestOutcome] = []
        for key in ready_keys:
            buf = self._buffers.pop(key, None)
            if not buf or not buf.lines:
                continue

            combined_lines: list[str] = []
            merged_atts: list[dict[str, Any]] = []
            first_url = ""
            msg_ids: list[str] = []

            for ln in buf.lines:
                msg_ids.append(ln.message_id)
                time_tag = ln.timestamp.strftime("%H:%M")
                combined_lines.append(f"[{time_tag} {ln.sender_name}] {ln.text}")
                merged_atts.extend(ln.attachments)
                if ln.source_url and not first_url:
                    first_url = ln.source_url

            full_block = "\n".join(combined_lines)
            # Pre-check whether the window looks remotely like an announcement/task
            has_signal = (
                any(k in full_block for k in NOTICE_KEYWORDS)
                or bool(merged_atts)
                or bool(first_url)
                or len(full_block) >= 45
            )
            if not has_signal:
                continue

            ext_id = f"{buf.group_id}:{msg_ids[0]}..{msg_ids[-1]}"
            senders = list(dict.fromkeys(ln.sender_name for ln in buf.lines))
            outcome = await ingest_item(
                session,
                source_type=buf.source_type,
                external_id=ext_id,
                title=f"{buf.group_name} 群通知",
                raw_content=full_block,
                channel_id=buf.channel_id,
                channel_name=buf.group_name,
                school_tag=buf.school_tag,
                sender_name=", ".join(senders[:3]),
                source_url=first_url,
                attachments=merged_atts,
                published_at=buf.last_at,
            )
            outcomes.append(outcome)

        return outcomes


group_buffer_manager = GroupMessageBufferManager()
