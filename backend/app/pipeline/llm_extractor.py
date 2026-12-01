import json
import re
from datetime import datetime, timedelta
from typing import Optional
from pydantic import BaseModel, Field
from openai import AsyncOpenAI
from app.pipeline.notice_classifier import OBJECTION_BOILERPLATE_RE

WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
WEEKDAY_MAP = {
    "一": 0,
    "二": 1,
    "三": 2,
    "四": 3,
    "五": 4,
    "六": 5,
    "日": 6,
    "天": 6,
}

CHATTER_EXACT = {
    "收到", "好的", "好滴", "明白", "1", "11", "111", "+1", "谢谢", "谢谢老师",
    "收到谢谢", "收到！", "好的！", "ok", "OK", "？", "?", "哈哈", "哈哈哈", "赞",
}

NOTICE_KEYWORDS = (
    "通知", "截止", "提交", "报名", "作业", "考试", "测验", "实验", "答辩",
    "奖学金", "助学金", "评优", "竞赛", "比赛", "讲座", "选课", "重修", "补考",
    "缓考", "四六级", "材料", "汇总", "表格", "附件", "请各位", "请同学",
    "@全体成员", "群公告", "延期", "推迟", "变更", "公示", "体测", "实习",
    "演出", "专场", "总决赛", "美育积分", "第二课堂", "考勤", "旷课",
    "上课啦", "工作通知", "消息中心",
)


class DeadlineNode(BaseModel):
    type: str = Field(default="材料提交")  # 报名截止 | 材料提交 | 考试/活动时间
    time: Optional[str] = Field(default=None)  # ISO YYYY-MM-DDTHH:MM:SS or None
    raw_text: str = Field(default="")
    is_uncertain: bool = Field(default=False)


class ExtractionResult(BaseModel):
    is_valid_notice: bool = True
    # actionable (需用户处理的事件) | announcement (单纯公示/声明)
    notice_type: str = "actionable"
    title: str
    summary: str
    category: str = "其他"
    target_audience: str = ""
    action_required: str = ""
    deadlines: list[DeadlineNode] = Field(default_factory=list)


def is_pure_chatter(text: str) -> bool:
    cleaned = re.sub(r"\s+", "", text or "")
    if not cleaned:
        return True
    if cleaned in CHATTER_EXACT:
        return True
    if re.fullmatch(r"[1+收到好谢!\uff01~～。.,，？?👍🙏]+", cleaned) and len(cleaned) <= 10:
        return True
    return False


def classify_category(title: str, content: str) -> str:
    # Prioritize title first to prevent incidental words in body from misclassifying
    for scope in (title, f"{title}\n{content[:400]}"):
        if any(k in scope for k in ("竞赛", "挑战杯", "互联网+", "国创", "大创", "数学建模", "ACM", "蓝桥杯", "大赛", "选拔赛", "演讲比赛", "总决赛", "决赛")):
            return "竞赛"
        if any(k in scope for k in ("作业", "实验报告", "习题", "章节测验", "客观题", "计算题")):
            return "作业"
        if any(k in scope for k in ("考试", "期末", "期中", "补考", "缓考", "四六级", "考场", "准考证", "研考", "初试", "复试")):
            return "考试"
        if any(k in scope for k in ("奖学金", "助学金", "评优", "三好", "优秀学生", "荣誉称号", "困难认定")):
            return "奖助评优"
        if any(k in scope for k in ("讲座", "报告会", "沙龙", "宣讲", "学术报告", "志愿", "演出", "交响乐", "音乐会", "美育", "第二课堂", "观赛", "观赏")):
            return "讲座活动"
        if any(k in scope for k in ("选课", "教务", "培养方案", "学分", "毕业设计", "开题", "转专业", "推免", "夏令营", "招生", "体测", "考勤", "旷课", "上课啦")):
            return "教务"
    return "其他"


def _infer_deadline_type(context: str) -> str:
    if any(k in context for k in ("报名", "选报", "申请", "填报")):
        return "报名截止"
    if any(k in context for k in ("考试", "开考", "讲座", "举办", "答辩", "会议", "宣讲", "时间：", "上演", "演出", "举行", "决赛", "比赛", "观赛", "观赏")):
        if not any(k in context for k in ("提交", "上交", "截止", "报送", "发至")):
            return "考试/活动时间"
    return "材料提交"


def extract_deadlines_heuristic(text: str, ref_time: datetime) -> list[DeadlineNode]:
    # Strip objection boilerplate so "公示期至11月23日，如有异议请申诉" doesn't create fake student DDLs
    cleaned_text = OBJECTION_BOILERPLATE_RE.sub("", text)
    results: list[DeadlineNode] = []
    seen_raw: set[str] = set()

    pattern_explicit = re.compile(
        r"(?:(?P<year>20\d{2})\s*[年\-/.])?"
        r"(?P<month>0?[1-9]|1[0-2])\s*[月\-/.]"
        r"(?P<day>[0-2]?\d|3[01])\s*日?"
        r"(?:\s*(?:\([周星期一二三四五六日天]+\)|（[周星期一二三四五六日天]+）))?"
        r"(?:\s*(?P<period>上午|下午|晚上|晚|中午|凌晨)?\s*"
        r"(?:(?P<hour>[01]?\d|2[0-4])\s*(?:[:：点时])\s*(?P<minute>[0-5]?\d)?\s*分?(?:\s*[\-~～至到]\s*[012]?\d\s*[:：点时]\s*[0-5]?\d)?)?)?"
    )

    for m in pattern_explicit.finditer(cleaned_text):
        raw = m.group(0).strip()
        start, end = max(0, m.start() - 22), min(len(cleaned_text), m.end() + 45)
        ctx = cleaned_text[start:end]
        # Require explicit action/deadline cues around the date so historical dates ("于4月17日举行" / "〔2017〕4号") aren't treated as DDLs
        if not any(
            w in ctx
            for w in ("截止", "前", "报名", "提交", "报送", "缴费", "考试时间", "补测时间", "时间：", "至", "延期", "推迟", "将在", "举行", "上演", "举办", "开讲", "演出", "决赛", "比赛")
        ):
            continue
        if any(past_cue in ctx for past_cue in ("已于", "分别于", "曾于")):
            continue
        if raw in seen_raw:
            continue
        seen_raw.add(raw)

        year = int(m.group("year")) if m.group("year") else ref_time.year
        month = int(m.group("month"))
        day = int(m.group("day"))
        period = m.group("period") or ""
        hour_str = m.group("hour")
        minute_str = m.group("minute")

        if hour_str is not None:
            hour = int(hour_str)
            minute = int(minute_str) if minute_str else 0
            if period in ("下午", "晚上", "晚") and hour < 12:
                hour += 12
            if hour == 24:
                hour, minute = 23, 59
        else:
            hour, minute = 23, 59

        try:
            dt = datetime(year, month, day, hour, minute)
            if not m.group("year") and (ref_time - dt).days > 180:
                dt = datetime(year + 1, month, day, hour, minute)
            results.append(
                DeadlineNode(
                    type=_infer_deadline_type(ctx),
                    time=dt.strftime("%Y-%m-%dT%H:%M:%S"),
                    raw_text=raw,
                    is_uncertain=False,
                )
            )
        except ValueError:
            continue

    pattern_rel = re.compile(
        r"(?P<rel>今天|今日|明天|明日|明晚|后天|本周[一二三四五六日天]|这周[一二三四五六日天]|周[一二三四五六日天]|下周[一二三四五六日天])"
        r"(?:\s*(?P<period>上午|下午|晚上|晚|中午)?\s*"
        r"(?:(?P<hour>[01]?\d|2[0-4])\s*(?:[:：点时])\s*(?P<minute>[0-5]?\d)?)?)?"
    )
    for m in pattern_rel.finditer(cleaned_text):
        raw = m.group(0).strip()
        start, end = max(0, m.start() - 16), min(len(cleaned_text), m.end() + 16)
        ctx = cleaned_text[start:end]
        if not any(w in ctx for w in ("截止", "前", "提交", "交", "报名", "考试", "晚", "点", "时间", "延期", "推迟", "改")):
            continue
        if raw in seen_raw:
            continue
        seen_raw.add(raw)

        rel = m.group("rel")
        base_date = ref_time.date()
        if rel in ("今天", "今日"):
            target_date = base_date
        elif rel in ("明天", "明日", "明晚"):
            target_date = base_date + timedelta(days=1)
        elif rel == "后天":
            target_date = base_date + timedelta(days=2)
        elif rel.startswith("下周"):
            wd = WEEKDAY_MAP[rel[-1]]
            days_ahead = (7 - base_date.weekday()) + wd
            target_date = base_date + timedelta(days=days_ahead)
        else:
            wd = WEEKDAY_MAP[rel[-1]]
            diff = wd - base_date.weekday()
            if diff < 0:
                diff += 7
            target_date = base_date + timedelta(days=diff)

        period = m.group("period") or ("晚" if rel == "明晚" else "")
        hour_str = m.group("hour")
        minute_str = m.group("minute")
        if hour_str is not None:
            hour = int(hour_str)
            minute = int(minute_str) if minute_str else 0
            if period in ("下午", "晚上", "晚") and hour < 12:
                hour += 12
            if hour == 24:
                hour, minute = 23, 59
        else:
            hour, minute = 23, 59

        dt = datetime(target_date.year, target_date.month, target_date.day, hour, minute)
        results.append(
            DeadlineNode(
                type=_infer_deadline_type(ctx),
                time=dt.strftime("%Y-%m-%dT%H:%M:%S"),
                raw_text=raw,
                is_uncertain=False,
            )
        )

    pattern_vague = re.compile(r"((?:本|下)?月(?:初|中旬|下旬|底)|(?:\d{1,2})月(?:上旬|中旬|下旬|底)|时间待定|另行通知)")
    for m in pattern_vague.finditer(cleaned_text):
        raw = m.group(1)
        if raw not in seen_raw:
            seen_raw.add(raw)
            results.append(
                DeadlineNode(
                    type="材料提交",
                    time=None,
                    raw_text=raw,
                    is_uncertain=True,
                )
            )

    return results[:5]


def heuristic_extract(
    source_type: str,
    title: str,
    content: str,
    ref_time: datetime,
    preset_notice_type: Optional[str] = None,
) -> ExtractionResult:
    full_text = f"{title}\n{content}".strip()
    if source_type in ("qq_group", "wechat_group"):
        if is_pure_chatter(full_text):
            return ExtractionResult(is_valid_notice=False, title="", summary="")
        has_kw = any(k in full_text for k in NOTICE_KEYWORDS)
        if not has_kw and len(full_text) < 20:
            return ExtractionResult(is_valid_notice=False, title="", summary="")

    clean_lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    derived_title = title.strip()
    if not derived_title or derived_title in ("作业通知", "考试通知", "通知", "群消息"):
        for ln in clean_lines:
            cleaned = re.sub(r"^\[.*?\]\s*", "", ln)
            if len(cleaned) >= 4:
                derived_title = cleaned[:48] + ("…" if len(cleaned) > 48 else "")
                break
        if not derived_title:
            derived_title = title.strip() or "校园通知事项"

    summary_text = " ".join(clean_lines)
    if len(summary_text) > 160:
        summary_text = summary_text[:158] + "…"
    elif not summary_text:
        summary_text = derived_title

    category = classify_category(derived_title, content)

    # Pure announcement: skip student action/deadline clutter
    if preset_notice_type == "announcement":
        return ExtractionResult(
            is_valid_notice=True,
            notice_type="announcement",
            title=derived_title,
            summary=summary_text,
            category=category,
            target_audience="",
            action_required="",
            deadlines=[],
        )

    deadlines = extract_deadlines_heuristic(full_text, ref_time)
    audience_match = re.search(
        r"((?:20\d{2}\s*级|全校|全体|本科生|研究生|大[一二三四])[^\n，。；]{0,16})",
        full_text,
    )
    audience = audience_match.group(1).strip() if audience_match else ""

    action_match = re.search(
        r"(请[^\n。；]{4,40}(?:提交|报名|参加|填写|查收|完成|确认|上传)[^\n。；]{0,18})",
        OBJECTION_BOILERPLATE_RE.sub("", full_text),
    )
    action = action_match.group(1).strip() if action_match else ""

    final_notice_type = preset_notice_type or (
        "actionable" if (deadlines or action or source_type == "chaoxing") else "announcement"
    )
    if final_notice_type == "announcement":
        deadlines = []

    return ExtractionResult(
        is_valid_notice=True,
        notice_type=final_notice_type,
        title=derived_title,
        summary=summary_text,
        category=category,
        target_audience=audience,
        action_required=action,
        deadlines=deadlines,
    )


def _strip_json_fence(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


async def extract_notice(
    *,
    source_type: str,
    title: str,
    content: str,
    llm_base_url: str,
    llm_api_key: str,
    llm_model: str,
    preset_notice_type: Optional[str] = None,
    ref_time: Optional[datetime] = None,
) -> ExtractionResult:
    now = ref_time or datetime.now().replace(microsecond=0)

    if source_type in ("qq_group", "wechat_group") and is_pure_chatter(f"{title} {content}"):
        return ExtractionResult(is_valid_notice=False, title="", summary="")

    # Fast path: if local keyword rules already determined it's a pure announcement, no need to burn AI tokens classifying it
    if preset_notice_type == "announcement":
        return heuristic_extract(source_type, title, content, now, preset_notice_type="announcement")

    if not llm_api_key or not llm_api_key.strip():
        return heuristic_extract(source_type, title, content, now, preset_notice_type=preset_notice_type)

    weekday_str = WEEKDAY_NAMES[now.weekday()]
    type_instruction = (
        f'预设分类已确定为 "{preset_notice_type}"，请保持 "notice_type": "{preset_notice_type}"。'
        if preset_notice_type
        else (
            '本地关键词未能确定性质，请你判断 "notice_type"：'
            '若属于需要学生报名/提交作业材料/参加考试体测/确认信息等需处理事项，填 "actionable"；'
            '若仅为获奖公示、录取结果公布、新闻喜报、制度声明等无需学生去办理的公示信息，填 "announcement"（注意：公示末尾套话“如有异议请申诉”仍属于 "announcement"）。'
        )
    )

    system_prompt = (
        "你是高校学生的校园通知提取助手。\n"
        f"当前参考时间：{now.strftime('%Y-%m-%d %H:%M:%S')} ({weekday_str})。\n"
        f"{type_instruction}\n"
        "请严格返回 JSON 对象（不要多余文字）：\n"
        "{\n"
        '  "is_valid_notice": boolean,\n'
        '  "notice_type": "actionable | announcement",\n'
        '  "title": "清晰准确的标题（不超45字）",\n'
        '  "summary": "1-2句简洁摘要",\n'
        '  "category": "作业 | 考试 | 教务 | 竞赛 | 讲座活动 | 奖助评优 | 其他",\n'
        '  "target_audience": "适用对象，无则空字符串",\n'
        '  "action_required": "需学生执行的具体动作，announcement 则留空字符串",\n'
        '  "deadlines": [\n'
        "    {\n"
        '      "type": "报名截止 | 材料提交 | 考试/活动时间",\n'
        '      "time": "YYYY-MM-DDTHH:MM:SS 或 null（announcement 类不要提取异议申诉期，留空数组 []）",\n'
        '      "raw_text": "原文时间词",\n'
        '      "is_uncertain": boolean\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    user_prompt = f"来源类型：{source_type}\n原始标题：{title}\n正文内容：\n{content[:5000]}"

    try:
        client = AsyncOpenAI(
            base_url=llm_base_url.strip() or "https://api.deepseek.com/v1",
            api_key=llm_api_key.strip(),
            timeout=25.0,
        )
        resp = await client.chat.completions.create(
            model=llm_model.strip() or "deepseek-chat",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
        )
        raw_json = _strip_json_fence(resp.choices[0].message.content or "{}")
        data = json.loads(raw_json)
        if preset_notice_type:
            data["notice_type"] = preset_notice_type
        elif data.get("notice_type") not in ("actionable", "announcement"):
            data["notice_type"] = "actionable"
        if data["notice_type"] == "announcement":
            data["deadlines"] = []
            data["action_required"] = ""
        allowed_cats = {"作业", "考试", "教务", "竞赛", "讲座活动", "奖助评优", "其他"}
        if data.get("category") not in allowed_cats:
            data["category"] = classify_category(data.get("title", title), content)
        return ExtractionResult.model_validate(data)
    except Exception:
        return heuristic_extract(source_type, title, content, now, preset_notice_type=preset_notice_type)
