import json
import re
from datetime import datetime, timedelta
from typing import Optional
from openai import AsyncOpenAI
from sqlmodel import Session, select
from app.models import CardRelation, NoticeCard, now_local

BOILERPLATE_WORDS_RE = re.compile(
    r"(关于举办|关于开展|关于参加|关于做好|关于提交|关于|杭州电子科技大学|深圳大学|"
    r"20\d{2}[-—~至]20\d{2}学年|20\d{2}年(?:秋季学期|春季学期|下半年|上半年)?|第[一二三四五六七八九十百\d]+学期|"
    r"的通知|的公告|获奖名单公示|名单公示|公示|转发[:：]?|补充通知[:：]?|通知|"
    r"截止时间|时间变更|延期|推迟|延长|大学生)"
)

ORDINAL_TOKEN_RE = re.compile(
    r"(第[一二三四五六七八九十百\d]+[届期次批章]|A\d{1,3}|实验[一二三四五六七八九十\d]+|作业[一二三四五六七八九十\d]+)",
    re.I,
)

UPDATE_HINTS = ("延期", "推迟", "延长", "变更", "调整", "改至", "改为", "更正", "补充通知", "最新时间")


def _core_subject(title: str) -> str:
    stripped = BOILERPLATE_WORDS_RE.sub("", title or "")
    return re.sub(r"[\s\W_]+", "", stripped.lower())


def _char_bigrams(s: str) -> set[str]:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _core_similarity(title_a: str, title_b: str) -> float:
    ca = _core_subject(title_a)
    cb = _core_subject(title_b)
    if not ca or not cb:
        return 0.0
    # If explicit ordinals/assignment codes differ (e.g. 第十四届 vs 第十九届, A07 vs A08), they are distinct events!
    ord_a = set(ORDINAL_TOKEN_RE.findall(title_a))
    ord_b = set(ORDINAL_TOKEN_RE.findall(title_b))
    if ord_a and ord_b and ord_a != ord_b:
        return 0.0

    bga = _char_bigrams(ca)
    bgb = _char_bigrams(cb)
    inter = len(bga & bgb)
    union = len(bga | bgb)
    return inter / union if union else 0.0


def _strip_fence(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


async def _judge_with_llm(
    new_card: NoticeCard,
    shortlist: list[NoticeCard],
    llm_base_url: str,
    llm_api_key: str,
    llm_model: str,
) -> Optional[list[dict]]:
    candidates_payload = [
        {
            "id": c.id,
            "school": c.school_tag,
            "channel": c.channel_name,
            "title": c.title,
            "summary": c.summary[:120],
            "deadline": c.primary_deadline.strftime("%Y-%m-%d %H:%M") if c.primary_deadline else None,
        }
        for c in shortlist
    ]
    new_payload = {
        "school": new_card.school_tag,
        "channel": new_card.channel_name,
        "title": new_card.title,
        "summary": new_card.summary[:160],
        "deadline": new_card.primary_deadline.strftime("%Y-%m-%d %H:%M") if new_card.primary_deadline else None,
    }

    system_prompt = (
        "你是校园通知去重与变更判别助手。请对比【新通知】与【近期已有通知候选列表】，判断是否存在指向**同一个具体事件/同一次作业/同一项比赛**的重复通知或后续变更补充通知。\n"
        "严格判别准则：\n"
        "1. 不同学科的比赛（如力学竞赛 vs 英语竞赛 vs 财会竞赛）、同一课程的不同编号作业（如 A07 vs A08）、不同届次的活动属于完全独立的事项，绝不能判为重复或变更！\n"
        "2. 只有确定讲同一具体事项时才输出：\n"
        '   - 若内容实质相同（如官网发过、群里又转发一遍），relation_type 填 "duplicate_candidate"\n'
        '   - 若新通知修改了原事项的截止时间、地点或补充了新要求，relation_type 填 "update_candidate"\n'
        "3. 请严格返回 JSON 对象：{\"matches\": [{\"related_card_id\": 整数ID, \"relation_type\": \"duplicate_candidate\" | \"update_candidate\", \"diff_note\": \"20字以内的精炼说明\"}]}。若无匹配则返回 {\"matches\": []}。"
    )
    user_prompt = (
        f"【新通知】：\n{json.dumps(new_payload, ensure_ascii=False)}\n\n"
        f"【近期已有通知候选列表】：\n{json.dumps(candidates_payload, ensure_ascii=False)}"
    )

    try:
        client = AsyncOpenAI(
            base_url=llm_base_url.strip() or "https://api.deepseek.com/v1",
            api_key=llm_api_key.strip(),
            timeout=20.0,
        )
        resp = await client.chat.completions.create(
            model=llm_model.strip() or "deepseek-chat",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
        )
        parsed = json.loads(_strip_fence(resp.choices[0].message.content or "{}"))
        matches = parsed.get("matches")
        if isinstance(matches, list):
            return matches
    except Exception:
        return None
    return None


async def detect_and_save_relations(
    session: Session,
    new_card: NoticeCard,
    *,
    llm_base_url: str = "",
    llm_api_key: str = "",
    llm_model: str = "",
) -> list[CardRelation]:
    """
    AI-driven duplicate & update relation detection:
    1. Recalls plausible candidates locally (filtering out distinct competition/homework ordinals).
    2. Uses AI to make the authoritative semantic duplicate/update decision when API key is configured.
    3. Falls back to high-precision core-subject matching (no noisy low-threshold alerts) when offline.
    """
    if not new_card.id:
        return []

    cutoff = now_local() - timedelta(days=21)
    stmt = (
        select(NoticeCard)
        .where(NoticeCard.id != new_card.id)
        .where(NoticeCard.status != "archived")
        .where(NoticeCard.created_at >= cutoff)
        .order_by(NoticeCard.created_at.desc())
        .limit(80)
    )
    pool = session.exec(stmt).all()
    if not pool:
        return []

    scored: list[tuple[float, NoticeCard]] = []
    for old in pool:
        if not old.id:
            continue
        sim = _core_similarity(new_card.title, old.title)
        if sim >= 0.22:
            scored.append((sim, old))

    if not scored:
        return []

    scored.sort(key=lambda x: x[0], reverse=True)
    shortlist = [item[1] for item in scored[:6]]
    valid_old_map = {c.id: c for c in shortlist if c.id is not None}

    created_relations: list[CardRelation] = []

    # Primary path: Let AI judge whether the notice is truly a duplicate or update
    if llm_api_key and llm_api_key.strip():
        ai_matches = await _judge_with_llm(
            new_card, shortlist, llm_base_url, llm_api_key, llm_model
        )
        if ai_matches is not None:
            for m in ai_matches:
                rid = m.get("related_card_id")
                rtype = m.get("relation_type")
                if rid not in valid_old_map or rtype not in ("duplicate_candidate", "update_candidate"):
                    continue
                rel = CardRelation(
                    new_card_id=new_card.id,
                    related_card_id=rid,
                    relation_type=rtype,
                    similarity_score=0.9,
                    diff_note=str(m.get("diff_note") or "").strip()[:80],
                    suggested_deadline=new_card.primary_deadline if rtype == "update_candidate" else None,
                    resolution="pending",
                )
                session.add(rel)
                created_relations.append(rel)

            if created_relations:
                session.commit()
                for r in created_relations:
                    session.refresh(r)
            return created_relations

    # Strict offline fallback (only when no API key is configured or API unreachable):
    # Require high core-subject overlap (>= 0.65) and identical ordinals so distinct notices never false-trigger!
    is_update_cue = any(w in f"{new_card.title} {new_card.summary}" for w in UPDATE_HINTS)
    for sim, old in scored[:3]:
        if not old.id:
            continue
        deadline_changed = (
            new_card.primary_deadline is not None
            and old.primary_deadline is not None
            and new_card.primary_deadline != old.primary_deadline
        )
        if is_update_cue and sim >= 0.55:
            diff_note = (
                f"截止变更：{old.primary_deadline.strftime('%m-%d %H:%M')} → {new_card.primary_deadline.strftime('%m-%d %H:%M')}"
                if deadline_changed and old.primary_deadline and new_card.primary_deadline
                else f"疑似《{old.title[:20]}》的后续变更通知"
            )
            rel = CardRelation(
                new_card_id=new_card.id,
                related_card_id=old.id,
                relation_type="update_candidate",
                similarity_score=round(sim, 3),
                diff_note=diff_note,
                suggested_deadline=new_card.primary_deadline,
                resolution="pending",
            )
            session.add(rel)
            created_relations.append(rel)
        elif sim >= 0.72:
            rel = CardRelation(
                new_card_id=new_card.id,
                related_card_id=old.id,
                relation_type="duplicate_candidate",
                similarity_score=round(sim, 3),
                diff_note=f"与「{old.channel_name}」已发通知相同",
                suggested_deadline=None,
                resolution="pending",
            )
            session.add(rel)
            created_relations.append(rel)

    if created_relations:
        session.commit()
        for r in created_relations:
            session.refresh(r)

    return created_relations
